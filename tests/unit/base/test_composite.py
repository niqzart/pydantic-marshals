from typing import Annotated, Any, Optional
from unittest.mock import Mock

import pytest
from pydantic import BaseModel, Field, ValidationError, create_model
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from pydantic_marshals.base import composite
from pydantic_marshals.base.models import MarshalBaseModel
from tests.unit.conftest import DummyFactory, MockStack


@pytest.fixture()
def composite_marshal_model_name() -> str:
    return "T"


@pytest.fixture()
def composite_marshal_model(
    composite_marshal_model_name: str,
) -> type[composite.CompositeMarshalModel]:
    return create_model(
        composite_marshal_model_name,
        __base__=composite.CompositeMarshalModel,
    )


def test_composite_model_config(
    composite_marshal_model: type[composite.CompositeMarshalModel],
) -> None:
    assert composite_marshal_model.model_config.get("from_attributes") is True


def test_generate_marshal_model_name(
    composite_marshal_model_name: str,
    composite_marshal_model: type[composite.CompositeMarshalModel],
) -> None:
    real_marshal_model_name = composite_marshal_model.generate_marshal_model_name()
    assert real_marshal_model_name == f"{composite_marshal_model_name}Marshal"


def test_convert_field_ignored(
    dummy_factory: DummyFactory,
    mock_stack: MockStack,
    composite_marshal_model: type[composite.CompositeMarshalModel],
) -> None:
    field_info_mock = Mock(FieldInfo)
    field_info_mock.metadata = []
    field_info_mock.annotation = dummy_factory("annotation")

    converted_field = composite_marshal_model.convert_field(field_info_mock)

    assert isinstance(converted_field, tuple)
    assert len(converted_field) == 2

    assert converted_field[0] is dummy_factory("annotation")
    assert converted_field[1] is field_info_mock


some_marshal_model = create_model("T", __base__=MarshalBaseModel)


@pytest.mark.parametrize(
    (
        "initial_annotation",
        "expected_annotation",
        "default",
    ),
    [
        pytest.param(
            Annotated[int, some_marshal_model],
            some_marshal_model,
            PydanticUndefined,
            id="required",
        ),
        pytest.param(
            Annotated[int | None, some_marshal_model],
            some_marshal_model | None,
            PydanticUndefined,
            id="required_union",
        ),
        pytest.param(
            Annotated[int | None, some_marshal_model],
            some_marshal_model | None,
            None,
            id="optional",
        ),
        pytest.param(
            Annotated[Optional[int], some_marshal_model],
            some_marshal_model | None,
            None,
            id="typing_optional",
        ),
        pytest.param(
            Annotated[int | None, some_marshal_model | None],
            some_marshal_model | None,
            PydanticUndefined,
            id="nullable_metadata",
        ),
        pytest.param(
            Annotated[int, some_marshal_model | None],
            some_marshal_model | None,
            None,
            id="nullable_metadata_only",
        ),
        pytest.param(
            Annotated[list[int], some_marshal_model],
            list[some_marshal_model],  # type: ignore[valid-type]
            PydanticUndefined,
            id="list",
        ),
        pytest.param(
            Annotated[list[int], some_marshal_model],
            list[some_marshal_model],  # type: ignore[valid-type]
            [],
            id="list_with_default",
        ),
        pytest.param(
            Annotated[list[int] | None, some_marshal_model],
            list[some_marshal_model] | None,  # type: ignore[valid-type]
            None,
            id="optional_list",
        ),
        pytest.param(
            Annotated[list[int] | None, some_marshal_model | None],
            list[some_marshal_model] | None,  # type: ignore[valid-type]
            None,
            id="optional_list_nullable_metadata",
        ),
    ],
)
def test_convert_field_unpacked(
    mock_stack: MockStack,
    composite_marshal_model: type[composite.CompositeMarshalModel],
    initial_annotation: Any,
    expected_annotation: Any,
    default: Any,
) -> None:
    some_field_info = FieldInfo.from_annotated_attribute(initial_annotation, default)

    converted_field = composite_marshal_model.convert_field(some_field_info)

    assert isinstance(converted_field, tuple)
    assert len(converted_field) == 2

    assert converted_field[0] == expected_annotation
    assert converted_field[1] is default


def test_build_marshal(
    dummy_factory: DummyFactory,
    mock_stack: MockStack,
    composite_marshal_model: type[composite.CompositeMarshalModel],
) -> None:
    model_fields_mock = mock_stack.enter_mock(
        composite_marshal_model,
        "model_fields",
        property_value={"field_name": dummy_factory("initial_field")},
    )
    generate_marshal_model_name_mock = mock_stack.enter_mock(
        composite_marshal_model,
        "generate_marshal_model_name",
        return_value=dummy_factory("name"),
    )
    convert_field_mock = mock_stack.enter_mock(
        composite_marshal_model,
        "convert_field",
        return_value=dummy_factory("converted_field"),
    )

    create_model_mock = mock_stack.enter_mock(
        composite, "create_model", return_value=dummy_factory("return")
    )

    assert composite_marshal_model.build_marshal() is dummy_factory("return")

    create_model_mock.assert_called_once_with(
        dummy_factory("name"),
        field_name=dummy_factory("converted_field"),
    )

    convert_field_mock.assert_called_once_with(dummy_factory("initial_field"))

    generate_marshal_model_name_mock.assert_called_once_with()
    model_fields_mock.assert_called_once_with()


class _ArbitraryRecord:
    def __init__(self, record_id: int, extra: str = "x") -> None:
        self.id = record_id
        self.extra = extra


class _RecordIDSchema(MarshalBaseModel):
    id: int


def test_nullable_annotated_marshal_metadata() -> None:
    class CompositeNullableAnnotation(composite.CompositeMarshalModel):
        item: Annotated[_ArbitraryRecord | None, _RecordIDSchema]

    instance_none = CompositeNullableAnnotation(item=None)
    assert isinstance(instance_none, CompositeNullableAnnotation)
    assert instance_none.item is None

    instance_obj = CompositeNullableAnnotation(item=_ArbitraryRecord(1))
    assert instance_obj.item is not None
    assert instance_obj.item.id == 1

    with pytest.raises(ValidationError):
        CompositeNullableAnnotation(item="invalid")  # type: ignore[arg-type]

    marshaled = CompositeNullableAnnotation.build_marshal()
    assert marshaled.model_validate(
        instance_none, from_attributes=True
    ).model_dump() == {"item": None}
    assert marshaled.model_validate(
        instance_obj, from_attributes=True
    ).model_dump() == {"item": {"id": 1}}


def test_nullable_marshal_in_metadata() -> None:
    class CompositeNullableMeta(composite.CompositeMarshalModel):
        item: Annotated[_ArbitraryRecord | None, _RecordIDSchema | None]

    instance_none = CompositeNullableMeta(item=None)
    assert isinstance(instance_none, CompositeNullableMeta)
    assert instance_none.item is None

    instance_obj = CompositeNullableMeta(item=_ArbitraryRecord(2))
    assert instance_obj.item is not None
    assert instance_obj.item.id == 2

    marshaled = CompositeNullableMeta.build_marshal()
    assert marshaled.model_validate(
        instance_none, from_attributes=True
    ).model_dump() == {"item": None}
    assert marshaled.model_validate(
        instance_obj, from_attributes=True
    ).model_dump() == {"item": {"id": 2}}


def test_nullable_typing_optional_and_list_and_alias() -> None:
    class CompositeVariants(composite.CompositeMarshalModel):
        opt_item: Annotated[Optional[_ArbitraryRecord], Optional[_RecordIDSchema]] = (
            None
        )
        items: Annotated[list[_ArbitraryRecord], _RecordIDSchema]
        opt_items: Annotated[list[_ArbitraryRecord] | None, _RecordIDSchema | None] = (
            None
        )
        aliased: Annotated[_ArbitraryRecord | None, _RecordIDSchema] = Field(
            default=None, alias="tbl"
        )

    instance = CompositeVariants(
        items=[_ArbitraryRecord(3)],
        tbl=_ArbitraryRecord(4),  # type: ignore[call-arg]
    )
    assert instance.opt_item is None
    assert [item.id for item in instance.items] == [3]
    assert instance.opt_items is None
    assert instance.aliased is not None and instance.aliased.id == 4

    instance_none_alias = CompositeVariants(
        items=[],
        tbl=None,  # type: ignore[call-arg]
    )
    assert instance_none_alias.aliased is None

    marshaled = CompositeVariants.build_marshal()
    assert marshaled.model_validate(instance, from_attributes=True).model_dump() == {
        "opt_item": None,
        "items": [{"id": 3}],
        "opt_items": None,
        "aliased": {"id": 4},
    }


def test_nested_composite_marshal_model_propagation() -> None:
    class Inner(composite.CompositeMarshalModel):
        item: Annotated[_ArbitraryRecord | None, _RecordIDSchema]

    class Outer(composite.CompositeMarshalModel):
        inner: Inner
        inner_opt: Inner | None = None
        inner_list: list[Inner] = Field(default_factory=list)
        inner_ann: Annotated[_ArbitraryRecord | None, Inner] = None
        inner_ann_nullable: Annotated[_ArbitraryRecord | None, Inner | None] = None

    outer = Outer(
        inner=Inner(item=None),
        inner_opt=Inner(item=_ArbitraryRecord(5)),
        inner_list=[Inner(item=_ArbitraryRecord(6))],
        inner_ann=Inner(item=_ArbitraryRecord(7)),
        inner_ann_nullable=None,
    )
    marshaled = Outer.build_marshal()
    assert not issubclass(
        marshaled.model_fields["inner"].annotation,  # type: ignore[arg-type]
        composite.CompositeMarshalModel,
    )
    assert isinstance(marshaled.model_fields["inner"].annotation, type)
    assert issubclass(marshaled.model_fields["inner"].annotation, BaseModel)
    assert marshaled.model_validate(outer, from_attributes=True).model_dump() == {
        "inner": {"item": None},
        "inner_opt": {"item": {"id": 5}},
        "inner_list": [{"item": {"id": 6}}],
        "inner_ann": {"item": {"id": 7}},
        "inner_ann_nullable": None,
    }
