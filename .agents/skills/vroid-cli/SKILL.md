---
name: vroid-cli
description: Use to run VRoid Studio on a private display.
---

# VRoid characters with vroid-cli

`vroid-cli` runs standalone VRoid Studio under Wine on a private display and
edits characters through VRoid's internal methods. It sends no mouse or
keyboard input and needs no OCR, MCP server, or account login. The user can keep
using their computer.

Get it once with
`nix shell github:krscott/vroid-cli github:krscott/vroid-cli#framewisp`, and
keep that build for the whole session. Inside the vroid-cli project's
`nix develop` shell, `vroid-cli` runs that working tree instead; enter the
shell from the checkout, then `cd` to your work directory before the first
`launch` and stay there, since relative paths resolve against the current
directory and the session's state lives at that directory's Git worktree root
(Recovery, below). Where each command runs in a fresh shell, run
`nix develop CHECKOUT -c CHECKOUT/scripts/dev/vroid-cli SESSION REQUEST` from
your work directory, where `CHECKOUT` is the vroid-cli checkout. It supports
VRoid Studio 2.16.0 on x86_64 Linux.

Every command is `vroid-cli SESSION REQUEST`. `REQUEST` is a JSON object,
`@path` to read one from a file, or `-` to read stdin. The first `launch` of a
new name creates the session; to delete one, `stop` it and remove its
directory (Recovery, below):

```sh
vroid-cli alice '{"method": "launch"}'
vroid-cli alice '{"method": "open", "path": "./alice.vroid"}'
vroid-cli alice '{"method": "categories", "section": "Body"}'
vroid-cli alice '{"method": "parameters", "section": "Body", "category": "Whole Body"}'
vroid-cli alice '{"method": "apply", "Body": {"Whole Body": {"Head Size": 0.125}}}'
vroid-cli alice '{"method": "apply", "Hairstyle": {"Front": {"Main Color": "#FF8C00"}}}'
vroid-cli alice '{"method": "items", "section": "Outfit", "category": "Tops"}'
vroid-cli alice '{"method": "thumbnails", "section": "Outfit", "category": "Tops", "path": "./tops.png"}'
vroid-cli alice '{"method": "apply", "Outfit": {"Tops": {"item": "159"}}}'
vroid-cli alice '{"method": "apply", "Outfit": {"Tops": {"Base Color": ["#B22222", "#FFFFFF"]}}}'
vroid-cli alice '{"method": "accessories"}'
vroid-cli alice '{"method": "apply", "Accessories": [{"item": "CatEar", "Color": "#3A2A20", "scale": [1.2, 1.2, 1.2]}]}'
vroid-cli alice '{"method": "import", "path": "./bow.vroidcustomitem"}'
vroid-cli alice '{"method": "export", "index": 0, "path": "./ears.vroidcustomitem"}'
vroid-cli alice '{"method": "dump"}' > alice.json
vroid-cli alice @alice.json
vroid-cli alice '{"method": "save", "path": "./alice-v2.vroid"}'
vroid-cli alice '{"method": "export_vrm", "path": "./alice.vrm", "title": "Alice", "author": "Sam"}'
vroid-cli alice '{"method": "render", "path": "./alice-side.png", "view": "side"}'
vroid-cli alice '{"method": "render", "path": "./alice-views.png", "view": ["front", "three_quarter", "side", "back"], "width": 512, "height": 1024, "reference": "./turnaround.png"}'
vroid-cli alice '{"method": "render", "path": "./alice-feet.png", "view": ["front", "side"], "frame": {"center": [0, 0.12, 0], "height": 0.6}}'
vroid-cli alice '{"method": "stop"}'
```

The JSON Schema at the end of `vroid-cli --agent-skill` lists every request
field and result.

## Scope

vroid-cli opens characters from existing `.vroid` files, creates characters from
VRoid's feminine and masculine bases, reads and sets the sliders in the Face and
Body sections and the colours in the Face, Hairstyle, and Body sections, sets
the base and shade colours of built-in outfit items, selects VRoid's built-in
items (hairstyle parts, face parts and sets, body items, outfit items), draws a
category's built-in item thumbnails labelled with their identifiers, adds,
removes, recolours, places, and reshapes built-in accessories (glasses, cat and
rabbit ears, cat, fox, and rabbit tails, hats), including their bone and shape
sliders, hides, locks, and renames any worn accessory, imports accessories from
`.vroidcustomitem` files the user provides and places, recolours, and reshapes
them, exports worn accessories to such files, renders the character to PNG from
the front, three-quarter, side, or back, whole or only its head or a region such
as the feet, one view or several side by side, optionally under a PNG or JPEG
reference image, at a fitted or given scale, saves characters, and exports the
character as VRM 1.0 or 0.0, with or without the body under clothes, for
Blender, game engines, and VRM viewers. It can't change outfit or accessory
textures or the colours of other custom items, import outfit custom items or
XWear (`.xwear`) items such as bags and belts, design new custom items, create
characters from VRoid's sample models (`open` a sample's `.vroid` instead), or
choose a VRM's licence or reduce its polygons, materials, or bones. To see the
character, use `render`, not screenshots of the editor window. Edits go through
`vroid-cli`, never Framewisp input. When a request needs anything vroid-cli
can't do, do the parts it can and tell the user which parts you couldn't.

Face "Ear" parameters shape human ears at the sides of the head. Animal ears
and tails are accessories.

## Rules

- Give each agent its own session name and use it on every command. A second
  command on a busy session fails at once; wait and run it again.
- A successful command prints one JSON value on stdout. A failed command exits
  nonzero with the reason on stderr; exit 2 is a usage error, such as an
  invalid request or session name, and nothing ran.
- Requests are strict: misspelled fields, strings for numbers, and repeated
  keys are refused.
- Use category names and labels exactly as `categories` and `parameters` return
  them. A label that appears more than once in a category, like "Nose Size" in
  Face Sets, takes an array with one value per occurrence, in `parameters`
  order. Outfit items have a "Base Color" and "Shade Color" per part, so an
  item with several parts takes an array of colours. VRoid has no names for the
  parts. To map them in one try, set each part's two colours to its own vivid
  colour, such as `"#FF0000"`, `"#00FF00"`, and `"#0000FF"` for three parts,
  `render` the front and back, then apply the undo file. A new item's parts are
  known only once it is worn: select it, list its `parameters`, then set its
  colours. A colour multiplies the item's texture: "Base Color" on its lit
  side, "Shade Color" on its shaded side, which includes back views.
  `"#FFFFFF"` shows the texture unchanged. Any colour tints the light areas of
  the texture but never lightens it, so a dark band, trim, or cuff stays dark
  whatever colour is set; choose another item for a light colour there. Inner
  Top and Inner Bottom items are flat black and have no colours; VRoid changes
  them only with Edit Texture, which vroid-cli can't use.
- `apply` accepts finite values within each slider's `min..max`, as
  `parameters` lists them, or `accessories` `sliders` for accessories, and
  colours as `"#RRGGBB"` where `parameters` lists a colour. Ranges differ even
  within one category: in Face Skin, "Ear Stretch" runs 0 to 1 but "Remove
  Ears" 0 to 100, where `1` is accepted and does almost nothing. List a
  category's `parameters`, or `accessories` for an accessory's sliders, before
  setting a slider for the first time. `apply` checks every value before
  changing any, and refuses the whole request for one bad value,
  except a new item's colours and an added accessory's colours and shape
  sliders, which it checks once they are worn; a refusal there stops `apply`
  after changes. Its result is `changed`, `discarded`, and `undo`, the path of
  a file written before the first change that holds an `apply` request
  restoring the previous values. Undo with `vroid-cli NAME @PATH`. When `apply`
  fails after changing something, its error names the same file. Undo files
  stay in the session; copy one to keep it after the session is deleted.
- Colours are the hex VRoid's editor shows, without alpha. Hairstyle's "Main
  Color" and "Highlight Color" (under Front, Back, and the other hair parts)
  are one pair for all hair; Base Hair has its own "Main Color".
- Some colours are shared: skin is one colour in Face Eyelids, Nose, and Skin
  and Body Whole Body. Set each in one place per request; the error names the
  conflict. Set Irises "R Eye" and "L Eye" separately; "Both Eyes" is refused.
- A colour that is unavailable for the character's selected item, such as Face
  Lips "Color" when the selected lips have no colour, is refused. Remove it
  from a template made from another character.
- Items have identifiers, not names: `items` lists a category's built-in
  items and the one it wears, as `"item"` in a template category. To choose
  one, view `thumbnails` for the category: one `.png` of VRoid's own
  thumbnail of each item, 10 per row in `items` order, labelled with its
  identifier. It takes about 2 s, changes nothing, and shows items in VRoid's
  default colours. Then select candidates and `render` them to compare.
  Inner Top and Inner Bottom thumbnails, like VRoid's picker, show flat black
  shapes, with the items' insides dark red; choose them by shape. `render`
  shows them only where other outfit items leave them uncovered. Selecting
  an item keeps every colour except the Outfit item's own, which start at
  the item's defaults, and resets Face Irises and Eyebrows values, so `apply`
  changes items first, then values. Setting an outfit colour keeps the item
  built in. `"item": null` takes off the item where `items` reports
  `removable`.
- VRoid takes off conflicting items itself, such as the dress when a top is
  selected; a request naming both is refused. Each Hairstyle Back item also
  brings its own Base Hair item, or none: Back `146` selects Base Hair `001`,
  `326` selects `Default`. Set Base Hair after Back, or in the same request, to
  keep another. `changed` counts only what the request names, but `undo`
  restores these too. Sets (Face Sets, Eyes Sets, Hairstyle Sets, Whole Sets)
  select the items of other categories, so name either a set or those items.
  `dump` omits sets.
- `"custom"` is a custom item, which `items` does not list, such as a
  texture-edited outfit or a sample model's item. `apply` refuses to change any
  item in a section that wears one, since VRoid may replace it and `undo`
  cannot restore it. To change items there anyway, `save` a copy of the
  character first, then add `"discard_custom": true`; the result's `discarded`
  names what VRoid replaced, which may be nothing. Undoing such a change needs
  the flag too. In a template, `"custom"` only keeps the target's own custom
  item; it cannot copy one to another character, where `apply` refuses it.
- `Accessories` in `apply` is every accessory to wear; `apply` adds and
  removes to match, and an omitted key leaves them alone. To add one, append
  it to `worn` from `accessories`, as the example's list would otherwise
  remove the rest. A pair of ears is one accessory; VRoid allows five.
- An accessory entry has an `item` from `accessories`, its "Color", its shape
  sliders by label, its `bone`, one of `accessories` `bones` such as
  `J_Bip_C_Head`, and its placement: `position` `[x, y, z]` in metres;
  `rotation`, angles `{"degrees": [x, y, z]}` or a unit quaternion `[x, y, z,
  w]`; and `scale` `[x, y, z]`, all in the bone's axes, below. VRoid's default
  placement is the identity, except that it fits hats on the Head about 0.13 m
  up and tilted 10° back, as `dump` shows. `"bone": null` is VRoid's None, with
  no placement. An omitted key keeps a worn accessory's value, or VRoid's
  default for an added one, whose colours and shape sliders are checked only
  once it is worn. Changing `bone` resets the placement to the identity, even a
  hat's back on the Head, so name the placement with the bone; remove and
  re-add a hat to fit it again.
- Bone axes follow the character in VRoid's A-pose: +x is the character's
  right, +y up, +z forward. A positive angle about x tips the front down,
  about y turns the front to the character's right, and about z lowers the
  character's left side. Angles turn z first, then x, then y, each about the
  bone's axes, as Unity's `Quaternion.Euler` does, so
  `{"degrees": [-20, 30, 0]}` droops a tail 20° and then swings it 30° to
  the character's left. Write rotations as angles; `dump` gives quaternions,
  where θ about x alone is `[sin(θ/2), 0, 0, cos(θ/2)]`, and `apply` refuses
  a quaternion that is not unit length. In VRoid 2.16.0, some bones tilt from
  these axes:

  | Bones | Tilt |
  | --- | --- |
  | Head, FaceEye, legs, feet | under 5° |
  | Hips, Spine, Neck | front down about 7°, 9°, 7° |
  | Chest, UpperChest | front up about 7°, 19° |
  | Shoulder; UpperArm, LowerArm, Hand | rolled down with the arm about 7°; 40° to 55°, so x runs along the arm |

  Tails are modelled to stick out level from Hips; a hat moved there tips 7°
  forward.
- Rotation and scale turn an accessory about its origin, which `position`
  places. Ears, glasses, and tails have theirs at the bone's joint, at the
  base of the skull for the Head, so rotating them alone swings them around
  it; a hat's is in its brim. To turn an accessory with rotation R and
  position p by T about a point c in bone axes, set rotation to T after R
  and position to c + T·(p − c). For a hat, c = p. Angles add when R and T
  turn about one axis, or T only about y; otherwise use the quaternion
  product T ⊗ R. Cat ears tilted back 20° about `[0, 0.15, 0]`, near the
  top of the head, take rotation `{"degrees": [-20, 0, 0]}` and position
  `[0, 0.009, 0.051]`. `render` the front and side to check.
- An accessory entry's `name` is a name the user gave it, which VRoid's
  accessory list shows, or null for VRoid's default name; leave it out when
  adding one from `available`, whose `name` is only VRoid's name for the item.
  `hidden` and `locked` are VRoid's Show / Hide and Lock / Unlock. `dump`
  always lists all three. `render` leaves hidden accessories out, and they
  don't affect its framing. A lock guards only VRoid's own editor: `apply`
  still changes and removes locked accessories.
- `import` wears the accessory in a `.vroidcustomitem` file as a new one, such
  as a bow the user bought or made; vroid-cli has none of its own. It reads as
  `"custom"` in `accessories` and `dump`; place, recolour, and reshape it
  through `apply` with a `"custom"` accessory entry, which keeps it. It keeps
  the file's `name`, `hidden`, and `locked`; set `"hidden": false` through
  `apply` to show it. Its `undo` removes it. A template cannot carry it to
  another character; `export` it by its index in `accessories` `worn` and
  `import` the file there.
- VRoid keeps an accessory kind's group (all glasses, all ears, all tails, all
  hats) even after the last accessory of that kind is removed. So `import`
  refuses a file whose accessory kind the character wears or wore as a built-in
  accessory, and `apply` refuses a built-in accessory whose accessory kind the
  character wears or wore as a custom accessory. An import's `undo` doesn't
  lift this, so `save` a copy before trying an import in a character that may
  need built-in accessories of that kind. Both errors say "Report this VRoid
  limit to the user": don't work around it silently. In your final report, tell
  the user the accessory kind and what you wanted to do, such as importing ears
  into a character that wore built-in cat ears.
- `accessories` `sliders` holds one list per `worn` accessory, in the same
  order: its shape sliders with `label`, `value`, `min`, and `max`, as
  `parameters` lists them. Bounds differ by slider, such as 0 to 100 for "Ear
  Size (Bigger)" and -1 to 1 for "Tail Length". An accessory that is not worn
  has no sliders yet: add it with `apply`, then list `accessories`.
- VRoid moves an accessory to another bone only while no other of its accessory
  kind (all glasses, all ears, all tails, all hats) is worn, so `apply` may
  remove and re-add the accessories of that kind to reach a template.
  Accessories of one item are interchangeable, and `dump` orders them by their
  values. Within an accessory kind, only accessories of one item may leave the
  default bone, all on one bone; `apply` refuses other combinations.
- `categories`, `parameters`, `items`, `accessories`, `dump`, `apply`,
  `import`, and `export` change which section VRoid's editor shows
  (`thumbnails` and `render` do not), and `parameters`, `dump`, and
  `apply` change its category, even when they change no value. `accessories`
  and accessory edits also add the accessories VRoid's editor does not offer,
  such as ears and tails, to its list.
  For comparable editor screenshots, run the same `parameters` request before
  each one.
- Categories share parameters: "Eye Size X" in Face Sets and in Eyeliner is
  one value. An `apply` request may name each label in only one category per
  section.
- `dump` returns an `apply` request with every item, accessory, and Face,
  Hairstyle, and Body slider value and colour, each value listed once under the
  first category that has it (skin under Face Eyelids, hair under Hairstyle
  Front). Save it as a template, edit or diff it with JSON tools, and apply it
  in any session.
- Paths in requests, including saved ones, resolve against the current
  directory, not the request file's.
- `save` needs a new `.vroid` path in an existing directory. It never
  overwrites. Choose a new versioned filename.
- `export_vrm` writes the open character to a new `.vrm` through VRoid's own
  export, usually in 6 to 15 seconds, without changing it. Blender's VRM
  add-on, game engines, and VRM viewers import it, so finish a character there
  with parts VRoid lacks, such as a bag (Finishing in Blender, below). `title`
  is the name the file gives the character; `author` is who gets credit, so ask
  the user rather than guess. `vrm_version` is `"1.0"`, the default, or `"0.0"`
  for apps that read only VRM 0.x. The file has VRoid's most restrictive licence
  (use by the author only, no redistribution or modification) and no polygon,
  material, or bone reduction; tell the user, who can change the licence in
  Blender's VRM add-on. Hidden accessories are left out of the file. The file
  includes the body under clothes, so a garment can be opened or removed later.
  `"include_covered": false` leaves out everything the textures hide, for a
  smaller file with fewer polygons when the character is only shown as it is.
- `render` writes a new `.png` of the open character, without changing it:
  `view` is `front` (the default), `three_quarter`, `side`, or `back`, or a
  list of them drawn left to right in one image; `three_quarter` and `side`
  show its left side. `frame: "head"` fits everything above the neck, so a
  front head view is a face close-up and a side head view shows ear shape.
  `width` and `height` are the size of each view and default to 1024; the
  whole image is at most 4096 pixels per side. Views are orthographic, and
  every view in one image shares one scale, so they compare directly with a
  reference turnaround. A body view fills its height when its width is at least
  about 3/4 of its height, and a head view when its width is about its
  height or more. Narrower views leave the spare height above the head: a
  512 by 1024 head view leaves about the top half empty. Render head views
  in their own square or wide image.
- A region frame shows any other part, such as boots, gloves, or a tail tip:
  `"frame": {"center": [x, y, z], "height": h}` puts one point at the centre of
  every view and shows `h` metres from bottom to top, cutting off what lies
  outside. The point is in metres from the floor under the character: +x is the
  character's right, +y up, +z forward. In square views, start with a height of
  0.6 around `[0, 0.12, 0]` for the feet, and of 0.25 around
  `[-0.47, 0.95, 0.07]` (feminine base) or `[-0.53, 1.04, 0.06]` (masculine
  base) for the left hand. The right hand has +x, but the side view shows the
  left one, which is nearer. Renders of one region, view, and size line up
  whatever is worn. The region sets the scale, so `scale` is refused with it;
  for s pixels per metre, set h to the view's height in pixels divided by s. A
  blank image means the region misses the character.
- To find the point to centre a region on, read it off an earlier render, with
  that result's `scale`. For a pixel `l` left of its view's own centre and `u`
  above it, negative to the right or below, y is cy + u/scale, and the front
  view gives x as cx + l/scale, the back view x as cx − l/scale, and the side
  view z as cz + l/scale. `[cx, cy, cz]` is the region's centre, or
  `[0, 0.476·height/scale, 0]` for a body view `height` pixels tall. Front and
  back views ignore z, and side views x, so one view is enough to find a point
  for that view.
- `reference` puts an existing PNG or JPEG, such as the user's turnaround, in a
  row above the views as wide as all of them and as tall as one, scaled to fit
  without changing its aspect ratio. List the views in the reference's order to
  compare each with the one above it; they line up view for view when the row
  has the reference's proportions, such as four 512 by 1024 views under a 2:1
  four-view turnaround. Transparent areas show the background. The reference
  keeps its own scale, not the character's. The reference is always drawn whole,
  so for a head view or a region that shows only part of the body, first crop
  the same part of one of its views, with the proportions of the view you
  render, and render that view alone under it. For a square front head view,
  crop a square around the front head, here 240 pixels wide and 136 right of and
  30 below the image's top left corner:
  `nix run nixpkgs#imagemagick -- turnaround.png -crop 240x240+136+30 +repage head.png`
- The body frame fits everything worn, so an item or edit that makes the
  character taller or wider, such as an ahoge, a hat, or a long top, changes
  the scale. A body view leaves room on both sides of the centre line for the
  farthest anything reaches from it in any direction, so anything that sticks
  out, such as a tail, shrinks the character in every view: in 512 by 1024
  views, a cat tail makes it about a quarter smaller. To compare the body with a
  reference at its size, render a region instead, which lets the tail run off
  the edges. The centre `[0, 0.476·h, 0]` puts the floor where a body view has
  it. In 512 by 1024 views, the arms need an h of about 2.25 on the feminine
  base, so `{"center": [0, 1.071, 0], "height": 2.25}`, and 2.5 on the masculine
  base. If you have a body view of the same size without the tail, its `height`
  divided by its `scale` is the h that matches it. If the accessory covers what
  you compare, hide it: set `"hidden": true` on its accessory entry in
  `accessories` `worn`, `apply` that list, render, and apply the result's
  `undo`.
- Each `render` result reports `scale` in pixels per metre; pass it back as
  `scale` to keep it, and renders of one view, frame, and size at one scale line
  up: the floor and centre line (body), or the neck and head (head), stay at the
  same pixels. A scale that would cut off the character in a requested view is
  refused, and the error names the largest that fits, edge to edge. For before
  and after images of an edit that may make the character taller or wider,
  multiply the "before" render's reported `scale` by 0.9, render the "before"
  again at that, and render the "after" at the same. `scale` is at least 1.
- `{"method": "new", "base": "Preset_F"}` (or `"Preset_M"`) starts a character
  from VRoid's feminine (or masculine) base instead of `open`; it works
  offline and wears only built-in items. It has no file until `save`, and one
  without edits stops without `force`, since `new` recreates it exactly.
- Opening or creating another character requires `save`, `stop`, and `launch`
  first.
- `stop` refuses while there are unsaved changes or a pending request. Save
  or wait first; send `{"method": "stop", "force": true}` only when discarding
  them is intended.
- Never repeat a timed-out `open`, `new`, `apply`, or `save` automatically.
  Inspect `status` and the result file named in the error first.

## Finishing in Blender

Checked with VRoid 2.16.0, Blender 5.2.3, and VRM add-on 4.10.5. Install the
add-on once, into a directory of your own so the user's Blender settings stay as
they are, and keep the variable set for every later run:

```sh
export BLENDER_USER_RESOURCES="$PWD/blender-user"
nix run nixpkgs#blender -- --online-mode --command extension install -s -e vrm
nix run nixpkgs#blender -- -b --python-exit-code 1 --python match.py
```

`match.py` imports a character and draws one view as `render` does, so the two
images overlay. Set the values at its top to one `view`, the `width` and
`height` of each view, and the `scale` that `render` reported:

```python
import bpy, math
from mathutils import Matrix

VRM, PNG = "/abs/alice.vrm", "/abs/alice-blender.png"
VIEW, WIDTH, HEIGHT, SCALE = "front", 1024, 1024, 610.0
LEGS = 4.5  # degrees; 6.5 for the masculine base

# Empties the scene. read_factory_settings would also disable the add-on.
bpy.ops.wm.read_homefile(use_empty=True)
bpy.ops.import_scene.vrm(filepath=VRM)
scene = bpy.context.scene
armature = next(o for o in scene.objects if o.type == "ARMATURE")

def turn(bone, axis, degrees):
    pose = armature.pose.bones[bone]
    joint = Matrix.Translation(pose.head)
    rotation = Matrix.Rotation(math.radians(degrees), 4, axis)
    pose.matrix = joint @ rotation @ joint.inverted() @ pose.matrix
    bpy.context.view_layer.update()

# Add your own parts here, in the T-pose and bound to the armature, so they
# follow the turns below.

# From the file's T-pose to VRoid's A-pose, each limb's lower bone first.
for side, sign in ("L", 1), ("R", -1):
    turn(f"J_Bip_{side}_LowerArm", "Z", -18 * sign)
    turn(f"J_Bip_{side}_UpperArm", "Y", 43.5 * sign)
    turn(f"J_Bip_{side}_Foot", "Y", LEGS * sign)
    turn(f"J_Bip_{side}_UpperLeg", "Y", -LEGS * sign)

def add(data, location, rotation):
    thing = bpy.data.objects.new(data.name, data)
    thing.location, thing.rotation_euler = location, rotation
    scene.collection.objects.link(thing)
    return thing

angle = math.radians({"front": 0, "three_quarter": 45, "side": 90, "back": 180}[VIEW])
camera = bpy.data.cameras.new("render")
camera.type, camera.ortho_scale = "ORTHO", max(WIDTH, HEIGHT) / SCALE
scene.camera = add(
    camera,
    (5 * math.sin(angle), -5 * math.cos(angle), HEIGHT / SCALE / 2.1),
    (math.radians(90), 0, angle),
)
add(bpy.data.lights.new("sun", "SUN"), (0, 0, 0), (math.radians(70), 0, 0))
scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
scene.render.film_transparent = True
scene.render.filepath = PNG
bpy.ops.render.render(write_still=True)
```

- Files of both VRM versions arrive in a T-pose, with the arms straight out and
  the legs parallel, while `render` shows VRoid's A-pose. After the turns above,
  everything but the fingers lies within 1 to 2 cm of `render`.
- The character stands on the origin in metres, faces -Y, and has its left at
  +X. `render`'s camera is orthographic, with the floor 1/42 of the image height
  (2.4%) above the bottom edge and the origin on the vertical centre line. For
  `frame: "head"`, the neck joint (`J_Bip_C_Neck`) takes the floor's place and
  the head joint (`J_Bip_C_Head`) the centre line's: add the neck's z to the
  camera's, and the head's x and y. For a region with centre `[x, y, z]`, use
  y as the camera's z, and add -x and -z to its x and y.
- The character is up to three meshes, `Body`, `Face`, and `Hair`, so clothes
  and accessories are materials of `Body`. Inner tops, inner bottoms, most
  socks, and some gloves have no mesh: they are painted into the skin texture,
  so change them there.
- Look materials up in the meshes' `material_slots`. `bpy.data.materials` also
  holds the add-on's outline copies, `MToon Outline (...)`, whose names contain
  the originals' names.
- Material names come from the mesh VRoid built the item on, not from its
  category: a boot cuff can be `Bottoms`, a bracelet `Onepiece`, and a frilled
  cuff `Tops`. An item can have several materials. A number after `_CLOTH`, such
  as `_CLOTH_01`, only tells apart materials that would share a name, even those
  of different items. Render with one hidden to see what it covers.
- Textures are named `_10`, `_12`, and so on, with numbers that change with the
  outfit. Find one through its material:
  `material.vrm_addon_extension.mtoon1.pbr_metallic_roughness.base_color_texture.index.source`
  is the image. The material's shaded side uses the same image, so edit it in
  place.
- Unless the file was exported with `"include_covered": false`, the skin under
  clothes is there, with inner wear painted on, but the skin texture's alpha
  hides it. To show it, set `material.vrm_addon_extension.mtoon1.alpha_mode` to
  `"OPAQUE"` on the `Body` material whose name contains `Body_00_SKIN`, and
  check that no skin shows through the clothes that remain. Leave every other
  material alone: in clothes, alpha cuts the garment's shape, and what it hides
  is mostly black.

## Timing and sandboxes

A new session's first `launch` is ready in about 15 seconds, later ones in a
few seconds; the default timeout is 120 seconds. Give `launch` a tool timeout
above that, or run it in the background. If it times out, its error says
whether VRoid keeps starting, so run `launch` again to keep waiting, or has
stalled, so run `stop`, then `launch`. Commands need local graphics and Unix
sockets, so a sandboxed harness may need its usual escalation.

## Recovery

`status` reports `running`, `ready`, `pending_request`, and the bridge's last
heartbeat, including `unsaved_changes` and `rebuilt`, the number of rebuilds
since the app instance started; only differences between two readings mean
anything. Session state lives in `.vroid/NAME/` at the Git worktree root (the
current directory outside Git), or under `VROID_STATE_DIR`. On failure, read
`runner.log`, `player.log`, `bepinex/LogOutput.log`, and
`bepinex/preloader.log` there; `previous/` holds the previous app instance's
logs.

- A pending request blocks new commands. Its result appears in
  `rpc/results/ID.json`. Restarting the session marks it as having an unknown
  outcome; check the character before editing again.
- If the private display was not shut down cleanly, run
  `framewisp /abs/path/.vroid/NAME/desktop recover` as the error says.
