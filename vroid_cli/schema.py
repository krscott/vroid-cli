"""Request and result models; the JSON Schema printed by --agent-skill comes from here."""

import json
import math
from collections import Counter
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveFloat,
    SerializerFunctionWrapHandler,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    field_serializer,
    field_validator,
    model_serializer,
    model_validator,
)

Section = Literal["Face", "Hairstyle", "Body", "Outfit"]
SECTIONS: tuple[Section, ...] = get_args(Section)

# As VRoid's editor shows it, on the same sRGB scale; there is no alpha.
Color = Annotated[
    str,
    StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$"),
    Field(description='a colour as "#RRGGBB"'),
]


def one_error(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    # Without this, a bad value gets one error per union member.
    try:
        return handler(value)
    except ValidationError:
        if isinstance(value, str):
            raise ValueError(
                f'{value!r} is neither a number nor a colour as "#RRGGBB"'
            ) from None
        raise ValueError(
            'expected a finite number or a colour as "#RRGGBB", or for a '
            "repeated label an array of numbers or of colours"
        ) from None


Value = Annotated[float | list[float] | Color | list[Color], WrapValidator(one_error)]
# VRoid's built-in bases, as Body Whole Body items name them.
Base = Literal["Preset_F", "Preset_M"]
# Marks a custom item.
CUSTOM = "custom"
# The pattern of an identifier. CUSTOM fits it too, and is no identifier.
Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_]+$")]


def no_default(schema: dict[str, Any]) -> None:
    # An omitted item is kept, while an explicit null takes it off.
    schema.pop("default", None)


def omittable(schema: dict[str, Any]) -> None:
    # A field that may be omitted but not null: its None default only marks it
    # omitted, which `not_null` enforces.
    no_default(schema)
    branches = [
        branch for branch in schema.pop("anyOf") if branch.get("type") != "null"
    ]
    schema.update(branches[0] if len(branches) == 1 else {"anyOf": branches})


class Model(BaseModel):
    # The defaults accept NaN, coerce "0.5" to 0.5, and drop misspelled fields.
    model_config = ConfigDict(
        strict=True, extra="forbid", allow_inf_nan=False, frozen=True
    )


class CategoryTemplate(BaseModel):
    """A category's item, slider values, and colours, keyed by label."""

    model_config = ConfigDict(
        strict=True, extra="allow", allow_inf_nan=False, frozen=True
    )
    # Types the extra labels; pyright cannot see pydantic allows narrowing it.
    __pydantic_extra__: dict[str, Value] = Field(init=False)  # pyright: ignore[reportIncompatibleVariableOverride]  # fmt: skip
    item: Identifier | None = Field(
        None,
        description="the item to wear: a built-in item's identifier as `items` "
        'lists it, or "custom" for the custom item that the '
        "category already wears; null takes off the item of a category that "
        "`items` reports as removable. Omit it to keep the current item.",
        json_schema_extra=no_default,
    )

    @model_serializer(mode="wrap")
    def omit_unset_item(self, handler: SerializerFunctionWrapHandler) -> Any:
        data = handler(self)
        if "item" not in self.model_fields_set:
            data.pop("item", None)
        return data


Template = Annotated[
    dict[str, CategoryTemplate],
    Field(
        description="category name -> label -> value: a number, or a colour "
        'as "#RRGGBB", and the optional "item". A label that occurs more than '
        "once in a category, such as an outfit's per-part colours, takes an "
        "array of its values in VRoid's order. Categories share sliders "
        "by label, so each slider's label may appear in only one "
        "category. Some colours are shared too, "
        "such as skin; set each in one place."
    ),
]


Vector3 = Annotated[list[float], Field(min_length=3, max_length=3)]
Quaternion = Annotated[list[float], Field(min_length=4, max_length=4)]


def product(a: list[float], b: list[float]) -> list[float]:
    """The Hamilton product a ⊗ b of quaternions [x, y, z, w]: b, then a."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]


class Degrees(Model):
    """Angles about a bone's axes, as Unity's Quaternion.Euler takes them."""

    # The order is part of the request's meaning (R-EDIT-17).
    degrees: Vector3 = Field(
        description="[x, y, z]: z degrees about the bone's z axis, then x about "
        "its x axis, then y about its y axis"
    )

    def quaternion(self) -> list[float]:
        def turn(axis: int, angle: float) -> list[float]:
            half = math.radians(angle) / 2
            parts = [0.0, 0.0, 0.0, math.cos(half)]
            parts[axis] = math.sin(half)
            return parts

        x, y, z = self.degrees
        return product(turn(1, y), product(turn(0, x), turn(2, z)))


def one_rotation_error(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    # Without this, a bad value gets one error per union member.
    try:
        return handler(value)
    except ValidationError:
        raise ValueError(
            "expected a unit quaternion [x, y, z, w], or angles as "
            '{"degrees": [x, y, z]}, of finite numbers'
        ) from None


Rotation = Annotated[Quaternion | Degrees, WrapValidator(one_rotation_error)]
# An accessory entry's keys, besides its item, that are not VRoid labels.
ACCESSORY_ENTRY_KEYS = (
    "bone",
    "position",
    "rotation",
    "scale",
    "name",
    "hidden",
    "locked",
)


class Accessory(BaseModel):
    """One worn accessory: its item, placement, name, visibility, and lock, and
    its colours and shape sliders, keyed by label."""

    model_config = ConfigDict(
        strict=True, extra="allow", allow_inf_nan=False, frozen=True
    )
    # Types the extra labels; pyright cannot see pydantic allows narrowing it.
    __pydantic_extra__: dict[str, Value] = Field(init=False)  # pyright: ignore[reportIncompatibleVariableOverride]  # fmt: skip
    item: Identifier = Field(
        description="a built-in accessory's identifier as `accessories` lists it, "
        'or "custom" for a worn custom accessory'
    )
    bone: Annotated[str, StringConstraints(min_length=1)] | None = Field(
        None,
        description="VRoid's joint name for the bone it hangs from, one of "
        "`accessories` `bones`, such as J_Bip_C_Head; null is VRoid's None, "
        "which takes no position, rotation, or scale. Omit it to keep a worn "
        "accessory's bone, or to add one on its default bone.",
        json_schema_extra=no_default,
    )
    position: Vector3 | None = Field(
        None,
        description="[x, y, z] in metres from the default placement, relative to "
        "the bone",
        json_schema_extra=omittable,
    )
    rotation: Rotation | None = Field(
        None,
        description="a unit quaternion [x, y, z, w] relative to the bone, or "
        'angles as {"degrees": [x, y, z]}; [0, 0, 0, 1] is the default. dump '
        "gives quaternions.",
        json_schema_extra=omittable,
    )
    scale: Vector3 | None = Field(
        None,
        description="positive [x, y, z] factors; [1, 1, 1] is the default",
        json_schema_extra=omittable,
    )
    name: str | None = Field(
        None,
        description="a name the user gave it, which VRoid's accessory list shows "
        "instead of the item's name; null is VRoid's default name for the item, "
        "in VRoid's language. Omit it to keep a worn accessory's name, or to add "
        "one with the default name.",
        json_schema_extra=no_default,
    )
    hidden: bool | None = Field(
        None,
        description="whether VRoid hides it, which leaves it out of `render`; "
        "false is the default",
        json_schema_extra=omittable,
    )
    locked: bool | None = Field(
        None,
        description="whether VRoid's editor locks it against changes; apply "
        "still changes and removes it. false is the default",
        json_schema_extra=omittable,
    )

    @field_validator("position", "rotation", "scale", "hidden", "locked", mode="before")
    @classmethod
    def not_null(cls, value: Any) -> Any:
        # Unlike a null bone, null has no meaning here; omit the key instead.
        if value is None:
            raise ValueError("give a value, or omit it to keep the current one")
        return value

    @field_serializer("rotation")
    def as_quaternion(
        self, rotation: Quaternion | Degrees | None
    ) -> list[float] | None:
        # The bridge, dump, and undo files know only quaternions.
        return rotation.quaternion() if isinstance(rotation, Degrees) else rotation

    @model_serializer(mode="wrap")
    def omit_unset_keys(self, handler: SerializerFunctionWrapHandler) -> Any:
        # An omitted key keeps the current value, while a null bone is None and
        # a null name is the default name.
        data = handler(self)
        for key in ACCESSORY_ENTRY_KEYS:
            if key not in self.model_fields_set:
                data.pop(key, None)
        return data


def resolved(value: Path, suffix: str, what: str) -> Path:
    path = (Path.cwd() / value).resolve()
    if path.suffix.lower() != suffix:
        raise ValueError(f"{what} paths must end in {suffix}")
    return path


def character_path(value: Path) -> Path:
    return resolved(value, ".vroid", "character")


def item_path(value: Path) -> Path:
    return resolved(value, ".vroidcustomitem", "custom item")


def existing_file(path: Path) -> Path:
    if not path.is_file():
        raise ValueError(f"{path} is not an existing file")
    return path


def new_file(path: Path) -> Path:
    """Refuse an existing destination or a missing directory (R-EDIT-4, R-VIEW-3)."""
    if path.exists() or path.is_symlink():
        raise ValueError(f"refusing to overwrite {path}")
    if not path.parent.is_dir():
        raise ValueError(f"{path.parent} is not a directory")
    return path


class Launch(Model):
    """Start an app instance, or wait until it is ready."""

    method: Literal["launch"]
    timeout: PositiveFloat = Field(120.0, description="seconds to wait for readiness")


class Status(Model):
    """Report the session's state."""

    method: Literal["status"]


class Stop(Model):
    """Stop the app instance and its private display."""

    method: Literal["stop"]
    force: bool = Field(
        False, description="stop despite unsaved changes or a pending request"
    )


class Open(Model):
    """Open the character in an existing .vroid file."""

    method: Literal["open"]
    path: Path

    @field_validator("path")
    @classmethod
    def existing(cls, value: Path) -> Path:
        return existing_file(character_path(value))


class New(Model):
    """Create a character from one of VRoid's built-in bases."""

    method: Literal["new"]
    base: Base = Field(
        description="VRoid's feminine (Preset_F) or masculine (Preset_M) base, "
        "named as Body Whole Body `items` lists it"
    )


class Categories(Model):
    """List a section's categories."""

    method: Literal["categories"]
    section: Section


class Parameters(Model):
    """List a category's sliders and colours."""

    method: Literal["parameters"]
    section: Section
    category: str


class Items(Model):
    """List a category's built-in items and the item it wears."""

    method: Literal["items"]
    section: Section
    category: str


class Accessories(Model):
    """List the worn accessories and the built-in accessory items that can be
    added."""

    method: Literal["accessories"]


class Dump(Model):
    """Return every item, accessory, slider value, and colour as an apply request."""

    method: Literal["dump"]


class Apply(Model):
    """Select items and accessories, and set slider values and colours.

    Every name, item, bound, and colour is checked before anything changes.
    Items and accessories change first, then values and colours.
    """

    method: Literal["apply"]
    Face: Template = Field(default_factory=dict)
    Hairstyle: Template = Field(default_factory=dict)
    Body: Template = Field(default_factory=dict)
    Outfit: Template = Field(default_factory=dict)
    Accessories: list[Accessory] | None = Field(
        None,
        description="every accessory to wear, in any order; apply adds and "
        "removes accessories to match, so list the worn ones to keep them. "
        "Accessories of one item are interchangeable: apply keeps the worn ones "
        "and may replace them with new ones of the same values. An added "
        "accessory takes VRoid's defaults for what its accessory entry leaves "
        "out. Omit it to keep the current ones.",
    )
    discard_custom: bool = Field(
        False,
        description="allow replacing or removing custom items and custom "
        "accessories; the result's `discarded` names them, and `undo` cannot "
        "restore them. Save a copy of the character first.",
    )

    @model_serializer(mode="wrap")
    def omit_defaults(self, handler: SerializerFunctionWrapHandler) -> Any:
        # Dumped templates and undo files leave accessories alone unless they
        # list them, and never discard anything.
        data = handler(self)
        if self.Accessories is None:
            data.pop("Accessories", None)
        if not self.discard_custom:
            data.pop("discard_custom", None)
        return data

    @model_validator(mode="after")
    def each_parameter_once(self) -> "Apply":
        # A slider's label in two categories of a section names one shared
        # parameter; the later value would silently win. Colour labels such as
        # "Color" repeat across unrelated colours; the bridge checks those.
        for section in SECTIONS:
            first: dict[str, str] = {}
            categories: dict[str, CategoryTemplate] = getattr(self, section)
            for category, values in categories.items():
                extra: dict[str, Any] = values.model_extra or {}
                for label, value in extra.items():
                    if isinstance(value, str) or (
                        isinstance(value, list) and value and isinstance(value[0], str)
                    ):
                        continue
                    if (other := first.setdefault(label, category)) != category:
                        raise ValueError(
                            f"{section}/{category}/{label} is the same parameter "
                            f"as {section}/{other}/{label}; set it once"
                        )
        return self


class Import(Model):
    """Wear the accessory in a .vroidcustomitem file as a new accessory.

    It reads as "custom" in `accessories` and `dump`; place, recolour, and
    reshape it with apply. Refused for a file that holds no accessory, and for
    an accessory of an accessory kind that the character wears or wore a
    built-in accessory of, such as ears from a file in a character that wore
    cat ears. Afterwards, apply refuses built-in accessories of its accessory
    kind in this character, even after its undo.
    """

    method: Literal["import"]
    path: Path

    @field_validator("path")
    @classmethod
    def existing(cls, value: Path) -> Path:
        return existing_file(item_path(value))


class Export(Model):
    """Write a worn accessory to a new .vroidcustomitem file in an existing
    directory, with its colours, shape sliders, and placement, which `import`
    wears in another character."""

    method: Literal["export"]
    index: NonNegativeInt = Field(
        description="the accessory's position in `accessories` `worn`, from 0"
    )
    path: Path

    @field_validator("path")
    @classmethod
    def new(cls, value: Path) -> Path:
        return new_file(item_path(value))


# Text with at least one character that is not white space, which VRoid's
# own export dialog requires of a VRM's title and author. VRM 1.0 itself
# refuses an empty name or author list.
MetaText = Annotated[str, StringConstraints(pattern=r"\S")]
VrmVersion = Literal["1.0", "0.0"]


class ExportVrm(Model):
    """Write the open character to a new .vrm file in an existing directory
    through VRoid's own VRM export, without changing the character. Apart from
    `include_covered`, the export uses VRoid's defaults: no polygon, material,
    or bone reduction, textures at their own size, and VRoid's most restrictive
    licence, which allows use by the author only and no redistribution or
    modification."""

    method: Literal["export_vrm"]
    path: Path
    title: MetaText = Field(
        description="the name the file's metadata gives the character (VRM 1.0 "
        "`name`, VRM 0.0 `title`)"
    )
    author: MetaText = Field(
        description="the author in the file's metadata (VRM 1.0 `authors`, VRM "
        "0.0 `author`); ask the user rather than guess"
    )
    vrm_version: VrmVersion = Field(
        "1.0",
        description="1.0, the current VRM, or 0.0 for apps that read only VRM "
        "0.x; Blender's VRM add-on reads both",
    )
    include_covered: bool = Field(
        True,
        description="include the body under clothes, which its texture's alpha "
        "hides; false leaves out everything that textures make transparent, for "
        "a smaller file with fewer polygons",
    )

    @field_validator("path")
    @classmethod
    def new(cls, value: Path) -> Path:
        return new_file(resolved(value, ".vrm", "VRM"))


class Save(Model):
    """Save the character to a new .vroid file in an existing directory."""

    method: Literal["save"]
    path: Path

    @field_validator("path")
    @classmethod
    def new(cls, value: Path) -> Path:
        return new_file(character_path(value))


ImageSize = Annotated[int, Field(ge=16, le=4096, description="pixels")]
MAX_IMAGE = 4096
View = Literal["front", "three_quarter", "side", "back"]


def one_view_error(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    # Without this, a bad value gets one error per union member.
    try:
        return handler(value)
    except ValidationError:
        raise ValueError(
            f"expected one of {', '.join(get_args(View))}, or a non-empty list of them"
        ) from None


class Region(Model):
    """A frame around a centre point, which cuts off what lies outside it."""

    center: Annotated[
        list[Annotated[float, Field(ge=-10, le=10)]],
        Field(min_length=3, max_length=3),
    ] = Field(
        description="[x, y, z], the point at the centre of every view, in metres "
        "from the floor under the character: x to the character's right, y up, "
        "and z forward"
    )
    height: Annotated[float, Field(ge=0.01, le=10)] = Field(
        description="metres from the bottom edge of a view to its top edge; the "
        "width follows from the view's proportions"
    )


def one_frame_error(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    # Without this, a bad value gets one error per union member.
    try:
        return handler(value)
    except ValidationError:
        raise ValueError(
            'expected "body", "head", or a region as {"center": [x, y, z], '
            '"height": h} in metres, with x, y, and z from -10 to 10 and h from '
            "0.01 to 10"
        ) from None


# File signatures of the reference image formats Unity decodes.
IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


class Render(Model):
    """Render the open character to a new PNG in an existing directory.

    Views are orthographic on a plain background, side by side in the order
    given, all at one scale. By default the scale fits the frame, so items that
    make the character taller or wider change it; pass `scale` from an earlier
    result to keep it. At one scale and size, the floor and the character's
    centre line (body), or its neck and head (head), stay at the same pixels.
    A region has the scale its height sets, so renders of one region, view, and
    size line up.
    """

    method: Literal["render"]
    path: Path
    view: Annotated[
        View | Annotated[list[View], Field(min_length=1)],
        WrapValidator(one_view_error),
    ] = Field(
        "front",
        description="one view, or a list drawn left to right; three_quarter and "
        "side show the character's left side",
    )
    frame: Annotated[
        Literal["body", "head"] | Region, WrapValidator(one_frame_error)
    ] = Field(
        "body",
        description="body fits the whole character; head fits everything "
        "above the neck, so a front head view is a face close-up; a region "
        "shows one part, such as the feet, and cuts off the rest",
    )
    width: ImageSize = Field(1024, description="pixels per view")
    height: ImageSize = Field(1024, description="pixels per view")
    reference: Path | None = Field(
        None,
        description="an existing PNG or JPEG image, such as a reference "
        "turnaround, drawn in a row above the views as wide as all of them and "
        "as tall as one, scaled to fit without changing its aspect ratio",
    )
    scale: Annotated[float, Field(ge=1)] | None = Field(
        None,
        description="pixels per metre, such as an earlier result's `scale` or a "
        "fraction of it; omit it to fit the frame. Refused if it would cut off "
        "the character, and with a region, whose height sets the scale.",
    )

    @field_validator("path")
    @classmethod
    def new(cls, value: Path) -> Path:
        return new_file(resolved(value, ".png", "image"))

    @field_validator("reference")
    @classmethod
    def image(cls, value: Path | None) -> Path | None:
        if value is None:
            return None
        path = existing_file((Path.cwd() / value).resolve())
        try:
            with path.open("rb") as file:
                start = file.read(8)
        except OSError as error:
            raise ValueError(f"cannot read {path}: {error.strerror}") from None
        if not start.startswith(IMAGE_SIGNATURES):
            raise ValueError(f"{path} is not a PNG or JPEG image")
        return path

    @property
    def views(self) -> list[View]:
        return [self.view] if isinstance(self.view, str) else self.view

    @model_validator(mode="after")
    def fits(self) -> "Render":
        width = len(self.views) * self.width
        height = self.height * (2 if self.reference else 1)
        if width > MAX_IMAGE or height > MAX_IMAGE:
            raise ValueError(
                f"the image would be {width}x{height} pixels; at most "
                f"{MAX_IMAGE} per side"
            )
        if isinstance(self.frame, Region) and self.scale is not None:
            raise ValueError(
                "a region's height sets its scale; omit scale, and for "
                f"{self.scale:g} pixels per metre set the region's height to "
                f"{self.height / self.scale:.6g}"
            )
        return self


class Thumbnails(Model):
    """Draw VRoid's thumbnail of every built-in item in a category to a new
    PNG in an existing directory.

    Thumbnails show each item in VRoid's default colours, in `items` order,
    10 to a row, each labelled with its identifier. Use them to choose items
    without wearing each candidate.
    """

    method: Literal["thumbnails"]
    section: Section
    category: str
    path: Path

    @field_validator("path")
    @classmethod
    def new(cls, value: Path) -> Path:
        return new_file(resolved(value, ".png", "image"))


Request = Annotated[
    Launch
    | Status
    | Stop
    | Open
    | New
    | Categories
    | Parameters
    | Items
    | Accessories
    | Dump
    | Apply
    | Import
    | Export
    | ExportVrm
    | Save
    | Render
    | Thumbnails,
    Field(discriminator="method"),
]
BridgeRequest = (
    Open
    | New
    | Categories
    | Parameters
    | Items
    | Accessories
    | Dump
    | Apply
    | Import
    | Export
    | ExportVrm
    | Save
    | Render
    | Thumbnails
)
REQUEST: TypeAdapter[Request] = TypeAdapter(Request)


class SessionStatus(Model):
    session: str
    directory: str
    private_display: str = Field(
        description="the directory to give `framewisp` to inspect the private display"
    )
    running: bool = Field(description="whether an app instance runs")
    ready: bool
    pending_request: bool
    bridge: dict[str, Any] | None = Field(description="the bridge's last status")


class Stopped(Model):
    session: str
    stopped: bool


class Opened(Model):
    opened: str


class Created(Model):
    created: Base


class Parameter(Model):
    label: str
    value: float
    min: float
    max: float


class ColorParameter(Model):
    label: str
    value: Color


class ItemList(Model):
    selected: str | None = Field(
        description='the worn built-in item, "custom" for a custom item, or null'
    )
    removable: bool = Field(description="whether the item can be taken off")
    set: bool = Field(
        description="selecting one of these items selects items in other "
        "categories, so `dump` lists those instead"
    )
    items: list[str] = Field(description="built-in item identifiers in VRoid's order")


class AvailableAccessory(Model):
    item: str
    name: str = Field(
        description="VRoid's name for the item, to recognise it; leave it out of an "
        "accessory entry you add, whose `name` would rename the accessory"
    )


class AccessoryList(Model):
    worn: list[Accessory] = Field(description="in the order `dump` lists them")
    sliders: list[list[Parameter]] = Field(
        description="one list per `worn` accessory, in the same order: its shape "
        "sliders in VRoid's order with their bounds, which differ by slider. An "
        "accessory's sliders are known only once it is worn."
    )
    available: list[AvailableAccessory] = Field(
        description="built-in accessory items, including ones VRoid's editor does not "
        "offer, such as animal ears and tails"
    )
    bones: list[str] = Field(description="the bones an accessory can hang from")

    @model_validator(mode="after")
    def sliders_per_accessory(self) -> "AccessoryList":
        if len(self.sliders) != len(self.worn):
            raise ValueError(
                f"{len(self.sliders)} slider lists for {len(self.worn)} accessories"
            )
        return self


class Applied(Model):
    changed: int = Field(
        description="number of items, accessories, and values that changed. Each "
        "element of a repeated label's array counts separately; values already "
        "equal to the request, and VRoid's own changes to other categories, "
        "don't count."
    )
    discarded: list[str] = Field(
        description="custom items and custom accessories that this request "
        "replaced or removed, which `undo` cannot restore"
    )
    undo: str = Field(
        description="path of an apply request, written before the first change, "
        "that restores the previous items, accessories, and values, except what "
        "`discarded` names; apply it with `@PATH`. Undoing an item change in a "
        "section that still wears a custom item needs discard_custom."
    )

    @field_validator("undo")
    @classmethod
    def applies(cls, value: str) -> str:
        return undo_file(value)


def undo_file(value: str) -> str:
    # Agents read the file only when they need it, so check it now.
    try:
        text = Path(value).read_text()
    except OSError as error:
        raise ValueError(f"cannot read {value}: {error.strerror}") from None
    if not isinstance(parse(text), Apply):
        raise ValueError(f"{value} is not an apply request")
    return value


class Imported(Model):
    imported: Accessory = Field(
        description="the new accessory's accessory entry, as `accessories` lists "
        'it: "custom"'
    )
    undo: str = Field(
        description="path of an apply request, written before the import, that "
        "removes the imported accessory; apply it with `@PATH`"
    )

    @field_validator("undo")
    @classmethod
    def applies(cls, value: str) -> str:
        return undo_file(value)


class Exported(Model):
    exported: str
    bytes: int


class ExportedVrm(Exported):
    vrm_version: VrmVersion


class Saved(Model):
    saved: str
    bytes: int


class Rendered(Model):
    rendered: str
    bytes: int


class RenderedViews(Rendered):
    scale: PositiveFloat = Field(
        description="pixels per metre of every view; pass it to a later render "
        "to draw at the same scale"
    )


class Thumbnailed(Rendered):
    columns: int = Field(description="thumbnails per row")
    items: list[str] = Field(
        description="item identifiers in the order the image shows them, "
        "left to right and then top to bottom"
    )


RESULTS: dict[str, TypeAdapter[Any]] = {
    "launch": TypeAdapter(SessionStatus),
    "status": TypeAdapter(SessionStatus),
    "stop": TypeAdapter(Stopped),
    "open": TypeAdapter(Opened),
    "new": TypeAdapter(Created),
    "categories": TypeAdapter(list[str]),
    "parameters": TypeAdapter(list[Parameter | ColorParameter]),
    "items": TypeAdapter(ItemList),
    "accessories": TypeAdapter(AccessoryList),
    "dump": TypeAdapter(Apply),
    "apply": TypeAdapter(Applied),
    "import": TypeAdapter(Imported),
    "export": TypeAdapter(Exported),
    "export_vrm": TypeAdapter(ExportedVrm),
    "save": TypeAdapter(Saved),
    "render": TypeAdapter(RenderedViews),
    "thumbnails": TypeAdapter(Thumbnailed),
}


def parse(text: str) -> Request:
    """Validate a request. Raises ValueError naming each bad field."""

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value = dict(pairs)
        if len(value) < len(pairs):
            counts = Counter(key for key, _ in pairs)
            duplicates = sorted(key for key, count in counts.items() if count > 1)
            raise ValueError(f"duplicate keys: {', '.join(duplicates)}")
        return value

    try:
        # pydantic keeps the last of duplicate keys; refuse them instead.
        json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError:
        pass  # pydantic reports invalid JSON below.
    except RecursionError:
        raise ValueError("request is nested too deeply") from None
    try:
        return REQUEST.validate_json(text)
    except ValidationError as error:
        raise ValueError(describe(error, tagged=True)) from None


def describe(error: ValidationError, *, tagged: bool = False) -> str:
    """One line per error: the field's path and the reason.

    `tagged` marks a request error, whose path starts with the method tag.
    """
    lines: list[str] = []
    for item in error.errors(include_url=False):
        field = ".".join(map(str, item["loc"][tagged:])) or (
            "request" if tagged else "result"
        )
        lines.append(f"{field}: {item['msg'].removeprefix('Value error, ')}")
    return "\n".join(lines)


def json_schema() -> dict[str, Any]:
    return {
        "request": REQUEST.json_schema(),
        "results": {
            method: adapter.json_schema() for method, adapter in RESULTS.items()
        },
    }
