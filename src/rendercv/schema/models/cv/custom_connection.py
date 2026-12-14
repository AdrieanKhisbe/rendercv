import warnings
from typing import Any

import pydantic

from ..base import BaseModelWithoutExtraKeys


class CustomConnection(BaseModelWithoutExtraKeys):
    """User-defined contact method with custom icon and URL.

    Why:
        Built-in social networks cover common platforms, but users need
        arbitrary contact methods (personal websites, custom platforms).
        CustomConnection provides a FontAwesome icon, display text, and
        optional URL for any contact channel.
    """

    fontawesome_icon: str
    placeholder: str
    url: pydantic.HttpUrl | None

    @pydantic.field_validator("url", mode="wrap")
    @classmethod
    def validate_contact_url(
        cls,
        value: Any,
        handler: pydantic.ValidatorFunctionWrapHandler,
        info: pydantic.ValidationInfo,
    ) -> pydantic.HttpUrl | None:
        try:
            return handler(value)
        except pydantic.ValidationError:
            mode = (
                info.context.get("contact_formats", "error")
                if isinstance(info.context, dict)
                else "error"
            )
            if mode not in ("warn", "off"):
                raise
            if mode == "warn":
                warnings.warn(
                    f"Invalid custom contact url: {value!r}; omitted",
                    UserWarning,
                    stacklevel=2,
                )
            return None
