from __future__ import annotations

from copy import copy
from types import NoneType
from typing import Any, get_args, get_origin

from pydantic import BaseModel, GetCoreSchemaHandler, create_model
from pydantic.fields import FieldInfo
from pydantic_core import CoreSchema

from pydantic_marshals.base.models import MarshalBaseModel
from pydantic_marshals.utils import is_optional, is_subtype


def _unwrap_optional(annotation: Any) -> tuple[Any, bool]:
    if is_optional(annotation):
        non_none_args = [arg for arg in get_args(annotation) if arg is not NoneType]
        if len(non_none_args) == 1:
            return non_none_args[0], True
    return annotation, False


def _extract_marshal_model(
    annotation: Any,
) -> tuple[type[MarshalBaseModel], bool] | None:
    inner, optional = _unwrap_optional(annotation)
    if is_subtype(inner, MarshalBaseModel):
        return inner, optional
    return None


def _convert_marshal_annotation(
    annotation: Any,
    model: type[BaseModel],
    *,
    force_optional: bool = False,
) -> Any:
    inner, optional = _unwrap_optional(annotation)
    is_list = is_subtype(get_origin(inner), list)
    result: Any = list[model] if is_list else model  # type: ignore[valid-type]
    if optional or force_optional:
        return result | None
    return result


def _propagate_composite(annotation: Any) -> Any:
    inner, optional = _unwrap_optional(annotation)
    if is_subtype(inner, CompositeMarshalModel):
        marshaled: Any = inner.build_marshal()
        return marshaled | None if optional else marshaled
    if is_subtype(get_origin(inner), list):
        args = get_args(inner)
        if len(args) == 1 and is_subtype(args[0], CompositeMarshalModel):
            item_model: Any = args[0].build_marshal()
            marshaled_list: Any = list[item_model]
            return marshaled_list | None if optional else marshaled_list
    return annotation


class CompositeMarshalModel(MarshalBaseModel):
    @classmethod
    def __get_pydantic_core_schema__(
        cls,
        source: Any,
        handler: GetCoreSchemaHandler,
    ) -> CoreSchema:
        if source is cls and hasattr(cls, "__pydantic_fields__"):
            original_fields = cls.__pydantic_fields__
            updated_fields: dict[str, FieldInfo] = {}
            changed = False
            for name, field in original_fields.items():
                if len(field.metadata) == 1:
                    extracted = _extract_marshal_model(field.metadata[0])
                    if extracted is not None:
                        model, meta_optional = extracted
                        new_field = copy(field)
                        new_field.annotation = _convert_marshal_annotation(
                            field.annotation,
                            model,
                            force_optional=meta_optional,
                        )
                        new_field.metadata = []
                        updated_fields[name] = new_field
                        changed = True
                        continue
                updated_fields[name] = field
            if changed:
                cls.__pydantic_fields__ = updated_fields
                try:
                    return handler(source)
                finally:
                    cls.__pydantic_fields__ = original_fields
        return handler(source)

    @classmethod
    def generate_marshal_model_name(cls) -> str:
        return f"{cls.__name__}Marshal"

    @classmethod
    def convert_field(cls, field: FieldInfo) -> tuple[Any, Any]:
        if len(field.metadata) == 1:
            extracted = _extract_marshal_model(field.metadata[0])
            if extracted is not None:
                model, meta_optional = extracted
                target_model: type[BaseModel] = (
                    model.build_marshal()
                    if issubclass(model, CompositeMarshalModel)
                    else model
                )
                converted = _convert_marshal_annotation(
                    field.annotation,
                    target_model,
                    force_optional=meta_optional,
                )
                return converted, field.default
        if field.annotation is None:
            raise TypeError("Annotation is somehow None")
        return _propagate_composite(field.annotation), field

    @classmethod
    def build_marshal(cls) -> type[BaseModel]:
        return create_model(  # type: ignore[call-overload, no-any-return]
            cls.generate_marshal_model_name(),
            **{
                file_name: cls.convert_field(field)
                for file_name, field in cls.model_fields.items()
            },
        )
