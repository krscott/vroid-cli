# vroid-cli requirements

Each requirement captures valuable behaviour or an invariant users rely on,
including latent durability, privacy, compatibility, and recoverability
guarantees. `GLOSSARY.md` defines the terms.

## Format

Write one requirement per bullet, as `- **R-AREA-N** [tag] Statement.` State
observable behaviour, not implementation, in short sentences.

Follow new or substantively changed requirements with a brief, indented
`Rationale:` paragraph. Explain why the guarantee matters, not how to implement
it; name non-obvious constraints when useful. Backfill existing rationales only
when relevant to the task, without a project-wide sweep. If the reason is unknown,
investigate or ask; never invent a rationale.

For new or substantively changed `[manual]` requirements, add a separate
indented `Manual test:` paragraph with concrete steps and expected results.
It says how to verify the behaviour; `Rationale:` says why it matters. Apply
this format when adding or editing requirements too; do not migrate or
backfill unrelated requirements.

- The ID is stable. Never renumber or reuse an ID. To drop a requirement,
  change its tag to `[retired]` and delete its text and rationale; the ID
  stays taken.
- `[test]`: a test that `just test` or `nix flake check` runs covers it. Each
  covering test carries the ID in a comment.
- `[manual]`: no automated test yet. A `Manual test:` paragraph says how an
  agent checks it.
- `[retired]`: no longer required. Kept so the ID stays taken.

## Sessions (SES)

- **R-SES-1** [test] A command that controls a session fails without effect
  while another command controls the same session.

  Rationale: Interleaved commands from two agents could open, edit, or save the
  wrong character, and neither agent could tell what happened.

- **R-SES-2** [test] `launch` reports success only after the app instance
  reports ready after that launch began.

  Rationale: A heartbeat file left by the previous app instance looks recent
  for a few seconds and would otherwise report a dead or still-starting one as
  ready.

- **R-SES-3** [test] Session state never appears as untracked files in Git,
  including when it is created inside another repository.

  Rationale: Session state holds proprietary VRoid files, Wine prefixes, and
  logs that must never be committed by accident.

- **R-SES-4** [test] Unless forced, `stop` refuses and leaves the app instance
  running while a request is pending or the bridge last reported unsaved
  changes. A bridge from an incompatible build, whose status this build cannot
  read, counts as reporting them.

  Rationale: Stopping discards unsaved changes, which may be the only copy of
  an agent's work.

- **R-SES-5** [retired]

- **R-SES-6** [retired]

- **R-SES-7** [manual: while a session is running, confirm no VRoid window
  appears on the user's desktop and the user's input reaches only their own
  apps] A session's app instance runs on a private display. It never draws on
  or reads input from the user's desktop.

  Rationale: Users keep working on their computer while agents edit
  characters.

- **R-SES-8** [test] `launch` never stops at VRoid's first-run welcome and terms
  dialogs. It accepts VRoid's terms in every session it starts, including a
  stopped session an earlier version left at those dialogs, and keeps VRoid's
  other preferences.

  Rationale: Agents launch sessions unattended, often in parallel and in evals,
  and cannot stop to ask a person to click through dialogs. The README states
  that using vroid-cli assumes the user has read and accepted VRoid Studio's
  terms.

- **R-SES-9** [test] A session needs no installation step. `launch` runs the
  VRoid and bridge that came with the vroid-cli build that ran it, in new
  sessions and in sessions that earlier versions installed, and no session can
  change them.

  Rationale: Per-session installs took 10 minutes or more and about 2 GB each,
  which made parallel agents and evals impractical. A per-session copy of the
  bridge could go stale or be left partly copied, and users could not repair a
  VRoid directory they did not create.

- **R-SES-10** [test] Garbage collection of the Nix store while a session's app
  instance runs never removes files it uses.

  Rationale: Sessions run for hours next to the user's other Nix work. A
  collection that removed VRoid's files would crash VRoid and lose unsaved
  changes.

- **R-SES-11** [test] When `launch` fails because the app instance exited or
  did not become ready, its error shows the last lines of the log that explains
  why.

  Rationale: The app instance runs on a private display, so an agent cannot see
  its errors any other way.

## Requests (RPC)

- **R-RPC-1** [test] A request runs only in the app instance it was addressed
  to.

  Rationale: A request prepared for an app instance that has since ended refers
  to state that no longer exists.

- **R-RPC-2** [test] A request that is still pending when a new app instance
  starts is reported as having an unknown outcome and never runs again. A
  result written before then is kept.

  Rationale: Replaying a mutation after an unknown outcome could apply it twice
  or apply it to a different character.

- **R-RPC-3** [test] A pending request blocks every new request and stays in
  place.

  Rationale: The pending request's outcome must be known before another edit
  builds on it.

- **R-RPC-4** [test] Commands never send requests to an app instance whose
  heartbeat is stale.

  Rationale: A request to a dead or hung app instance stays pending and blocks
  the session until a new app instance starts.

- **R-RPC-5** [test] A request runs at most once. The CLI never repeats a
  request automatically.

  Rationale: A repeated mutation can apply twice after an ambiguous failure.

- **R-RPC-6** [test] Every request's result stays available for inspection
  after its command ends.

  Rationale: After a timeout or crash, the result shows whether an edit or save
  happened.

## Command output (CLI)

- **R-CLI-1** [test] A successful command prints exactly one JSON value on
  stdout and exits 0.

  Rationale: Agents and scripts parse stdout directly.

- **R-CLI-2** [test] A failed command exits nonzero, prints its reason on
  stderr, and prints nothing on stdout.

  Rationale: Callers must never mistake a partial or diagnostic output for a
  result.

- **R-CLI-3** [test] A request with an unknown method or field, a value of the
  wrong type, or a repeated key fails as a usage error before any session state
  is touched.

  Rationale: A misspelled option or coerced value would otherwise be ignored or
  reinterpreted, and the agent would believe it took effect.

- **R-CLI-4** [test] Whatever vroid-cli prints, a reader that closes stdout
  early leaves the exit status as it would have been and causes no message
  about the closed output.

  Rationale: Agents pipe results and the guide into tools such as `head`. The
  exit status must still say whether the request, which may have changed the
  character, succeeded, and an error about the pipe would look like a failed
  request.

## Editing (EDIT)

- **R-EDIT-1** [manual] Every value `apply` can set reads back unchanged after
  a save, a full restart and a reopen.

  Rationale: Saved characters are the deliverable of an editing session.

  Manual test: Run `just gui-smoke SESSION SOURCE.vroid` with an editable
  character. It saves at least one of everything `apply` can set, including an
  item in a Hairstyle and an Outfit category, an Outfit colour, and an
  accessory with a colour, a bone other than its default, a position, rotation
  and scale, a shape slider, a custom name, and hidden and locked set, and
  passes only if each reads back unchanged.

- **R-EDIT-2** [test] `apply` refuses a value that is not finite, or a colour
  that is not `#RRGGBB`, before contacting the bridge.

  Rationale: Non-finite values can corrupt a character without any visible
  error. A malformed colour has no single meaning; guessing one, such as
  shorthand or alpha, would change the character silently.

- **R-EDIT-3** [manual] `apply` refuses a request in which any value is outside
  its slider's bounds or of the wrong type, names a category, parameter, item
  or bone that is unknown or ambiguous, gives the wrong number of values for a
  label, sets one shared colour more than once, selects items that VRoid cannot
  wear together, puts accessories of one accessory kind on bones that VRoid
  cannot combine, or adds a built-in accessory when the character wears or wore
  a custom accessory of its accessory kind, and changes nothing. Values that
  R-EDIT-13 covers are checked as R-EDIT-13 says.

  Rationale: VRoid's own controls never produce out-of-range values, so VRoid's
  behaviour for them is unknown. A partly applied template leaves a character
  that matches neither the old nor the new version. A shared colour set twice
  in one request would take whichever value came last. VRoid silently takes off
  an item that conflicts with a newly selected one, such as a top when a dress
  is selected, so the template would not read back. VRoid changes an
  accessory's bone only while no other accessory of its accessory kind is worn,
  and gives every other one the default bone or a copy of another's, so some
  combinations of bones cannot be built. A rotation that is not a unit
  quaternion, or a scale that is not positive, distorts the accessory; VRoid's
  own controls never produce one. VRoid adds a built-in accessory to the group
  of a custom accessory of its accessory kind, so it would read as `custom` and
  lose its identifier. VRoid keeps that group after the last accessory of that
  kind is removed.

  Manual test: `just gui-smoke` applies one valid value, one above its
  maximum, an unknown parameter, an unknown category, a number for a colour,
  one shared colour in two categories, an unknown item, a dress with a top, an
  accessory rotation that is not a unit quaternion, an unknown bone, and an
  accessory shape slider above its maximum, then checks the error and that the
  values are unchanged.

- **R-EDIT-4** [test] `save` refuses an existing destination and leaves it
  unchanged.

  Rationale: The destination may be an earlier deliverable.

- **R-EDIT-5** [manual: `just gui-smoke` checks that the session's Framewisp
  input log is unchanged by the workflow] Editing sends no pointer or keyboard
  input to VRoid.

  Rationale: Synthetic input depends on the exact screen layout and fails
  silently when it changes.

- **R-EDIT-6** [manual] `open`, `new`, and `apply` succeed only after VRoid has
  finished rebuilding the character's model with the result.

  Rationale: Commands that run during a rebuild read stale values or save a
  half-rebuilt model.

  Manual test: `just gui-smoke` checks that `status` reports a higher
  `rebuilt` count and no rebuild running right after each `apply` and `new`,
  and that values read back after `open`.

- **R-EDIT-7** [manual: `just gui-smoke` applies a template dumped before its
  edits after a restart and compares a new dump with it, including items and
  accessories] Applying `dump` output reproduces every dumped value exactly, in
  any app instance, except custom items, which have no identifier (R-EDIT-10).

  Rationale: Agents save, diff, and reapply templates to reuse characters. A
  template that drops or rounds values changes a character silently.

- **R-EDIT-8** [manual: `just gui-smoke` checks that each colour it sets reads
  back as the same hex; compare one with the colour VRoid's editor shows in a
  Framewisp screenshot] A colour reads and writes as the `#RRGGBB` value
  VRoid's editor shows for it.

  Rationale: Agents match colours against references and VRoid's own editor. A
  colour-space, rounding, or alpha mismatch would shift every colour without an
  error.

- **R-EDIT-9** [manual: `just gui-smoke` compares `items` output and a `dump`
  from before and after a restart] An item identifier names the same built-in
  VRoid item in every session and after every restart of the pinned VRoid
  version.

  Rationale: Agents keep templates and notes that refer to items by identifier
  and apply them in other sessions. An identifier that changed meaning would
  dress the character in the wrong item without an error.

- **R-EDIT-10** [manual: open a character that wears a custom item, apply a
  built-in item to that category without the flag and check it's refused and
  `dump` is unchanged, then apply it with the flag and check the result names
  the replaced item] `apply` replaces or removes a custom item only when the
  request explicitly allows it, and its result then names each one that its
  undo file cannot restore. Otherwise it refuses the request and changes
  nothing.

  Rationale: Custom items, like texture-edited outfits or items of sample
  models, have no identifier, so the undo file cannot put them back. An agent
  that means to discard one says so, and saves a copy of the character first if
  it may want the item back.

- **R-EDIT-11** [manual] Before `apply` or `import` changes anything, it writes
  its undo file, a template in a new file that restores everything the request
  changes, including what VRoid changes with an item, except what its result
  names in `discarded` (R-EDIT-10) and the accessory group that VRoid keeps
  after an `import` (R-EDIT-15). Its result, and its error after a change, name
  the file.

  Rationale: Agents try edits and back out the ones that don't match a
  reference. The file survives a failed or interrupted `apply`, and keeping the
  template out of the result keeps the result short enough to read.

  Manual test: `just gui-smoke` applies the undo file of a value `apply`, of an
  item and accessory `apply`, and of an `apply` that removes one of two
  accessories of one accessory kind after moving it to another bone, placing
  it, reshaping it, renaming it, and hiding and locking it, and compares `dump`
  with one taken before each.

- **R-EDIT-12** [manual] Setting the colour of a built-in outfit item keeps it
  the same built-in item.

  Rationale: An item that became custom would lose its identifier, so
  templates and undo files could not restore it, and later item changes in its
  section would need `discard_custom` (R-EDIT-10). VRoid's texture editor
  saves edits as custom items, so this guarantee is easy to lose.

  Manual test: `just gui-smoke` sets an Outfit colour, then checks that
  `items` names the same built-in item after the edit and after a save, a full
  restart and a reopen.

- **R-EDIT-13** [manual] `apply` checks a colour of a category whose item the
  request changes, directly or through VRoid, and a colour or shape slider of
  an accessory the request adds, once the new item or accessory is worn. A
  refusal then stops `apply`, and its undo file restores what changed
  (R-EDIT-11).

  Rationale: An item's colours and an accessory's shape sliders are known only
  once it is worn: a new outfit item brings its own parts and colours, a new
  Face item can make a colour unavailable, and a new accessory brings its own
  sliders.

  Manual test: `just gui-smoke` applies a request that selects another top
  with more colours than it has, and one that adds an accessory with a shape
  slider above its maximum. It checks that each error names the undo file, and
  that applying the undo file restores a `dump` taken before.

- **R-EDIT-14** [manual] `new` creates a character from VRoid's built-in
  feminine or masculine base without network access. Each base gives the same
  character in every session, and it wears only built-in items.

  Rationale: Agents start characters from scratch, often in sandboxes and evals
  without network access. A base that differed between sessions would make
  templates and renders from one session misleading in another, and a custom
  item would need `discard_custom` (R-EDIT-10) before any item change in its
  section.

  Manual test: `just gui-smoke` creates a character from each base, checks
  that `dump` names no `"custom"` item and that it matches a `dump` of the
  same base taken after a restart, and renders it. After a change to the
  VRoid pin, also check by hand that `new` succeeds with each base in a
  session launched without network access: for each base, take a session that
  is not running, launch it as below, then run `new` as usual; the app
  instance keeps the namespaces `launch` started it in. In this
  unprivileged launch, the outer user namespace may mount a tmpfs, which gives
  Xwayland a socket directory it owns, and the inner one restores the user
  that owns the session:

  ```sh
  unshare -r --net --mount sh -c 'mount -t tmpfs tmpfs /tmp/.X11-unix &&
    exec unshare --user --map-user="$1" --map-group="$2" vroid-cli "$3" "{\"method\": \"launch\"}"' \
    - "$(id -u)" "$(id -g)" SESSION
  ```

- **R-EDIT-15** [manual] `import` adds the accessory in a `.vroidcustomitem`
  file to the character without a file dialog and changes nothing else. The
  accessory reads as `custom`, and `apply` recolours, reshapes, and places it
  like a built-in accessory. `import` refuses a file that VRoid cannot import
  or that holds no accessory, and an accessory that VRoid's accessory limits or
  a built-in accessory of its accessory kind that the character wears or wore
  does not allow, and then changes nothing.

  Rationale: Reference characters wear accessories that VRoid does not ship,
  such as bows, which users buy or make as custom item files. VRoid's file
  dialog, and the dialog it shows at its accessory limit, would block the
  private display, where no one can close them. VRoid puts an accessory
  imported next to a built-in one of its accessory kind into the built-in's
  group, where nothing marks it as imported, so it would read as the built-in
  item, and templates and undo files would silently drop its texture. VRoid
  keeps that group after the last accessory of that kind is removed.

  Manual test: `just gui-smoke` exports an accessory it recoloured, reshaped,
  and moved, imports the file into a new character, and checks that the new
  accessory reads as `custom` with the same values and that `apply` changes its
  colour and placement. It checks that a file that holds no accessory, and an
  accessory while the character wears a built-in one of its accessory kind, are
  refused with `dump` unchanged, and that the import's undo file restores a
  `dump` taken before it.

- **R-EDIT-16** [manual] `export` writes a worn accessory to a new
  `.vroidcustomitem` file without a file dialog and changes nothing in the
  character. `import` of that file in any character that R-EDIT-15 allows adds
  an accessory with the same colours, shape sliders, and placement. `export`
  refuses an existing destination and leaves it unchanged.

  Rationale: A custom accessory's item has no identifier, so a template cannot
  carry it to another character; a file can. The destination may be an earlier
  deliverable.

  Manual test: `just gui-smoke` exports a recoloured, reshaped, and moved
  accessory, checks that `dump` and `unsaved_changes` are unchanged, imports
  the file into another character, and compares the new accessory entry with
  the exported accessory's. It checks that an existing destination is refused
  and left unchanged.

- **R-EDIT-17** [test] `apply` takes an accessory's rotation as a unit
  quaternion or as angles `[x, y, z]` in degrees. Angles turn the accessory
  z degrees about the bone's z axis, then x degrees about its x axis, then
  y degrees about its y axis.

  Rationale: Agents write rotations by hand, and a hand-written quaternion is
  easy to round off unit length or to combine wrongly from a pitch and a yaw.
  The order of the angles is fixed, because a request whose angles changed
  meaning between versions would place accessories wrongly without an error.

- **R-EDIT-18** [manual] `export_vrm` writes the open character to a new VRM
  1.0 or VRM 0.0 file without a dialog and changes nothing in the character.
  The file names the title and author that the request gives. Unless the
  request leaves it out, the file includes the body under clothes. Blender's
  VRM add-on imports the file as a humanoid armature with the character's
  meshes and materials.

  Rationale: Blender, game engines, and VRM viewers read VRM, not `.vroid`
  files. Agents finish characters there with parts that VRoid has no item for,
  such as bags and belts. VRoid's own export opens dialogs that no one can
  close on the private display. An export that changed the character would make
  a hand-off look like an edit. An agent that opens or removes a garment in
  Blender needs the body under it. Apps that only show the character need fewer
  triangles.

  Manual test: `just gui-smoke` exports an edited character as VRM 1.0 and as
  VRM 0.0, each with and without the body under clothes. It checks that `dump`,
  `unsaved_changes`, a render, and the Framewisp input log are unchanged, that
  each file is a binary glTF with the VRM extension of its version, the title,
  the author, and the humanoid bones, and that the files with the body under
  clothes have more skin triangles. After a change to the VRoid pin, also
  import a file of each version headless, with the VRM add-on installed as the
  agent skill's "Finishing in Blender" section says. Each file must print
  `{'FINISHED'}`, one armature, its meshes and materials, and the title and
  author. Run the command without this list's two-space indent, which Python
  would reject:

  ```sh
  nix run nixpkgs#blender -- -b --python-exit-code 1 --python-expr '
  import bpy, sys
  for path in sys.argv[sys.argv.index("--") + 1:]:
      bpy.ops.wm.read_homefile(use_empty=True)
      result = bpy.ops.import_scene.vrm(filepath=path)
      kinds = [o.type for o in bpy.data.objects]
      ext = next(o for o in bpy.data.objects if o.type == "ARMATURE").data.vrm_addon_extension
      meta = ext.vrm1.meta if ext.is_vrm1() else ext.vrm0.meta
      names = (meta.vrm_name, [a.value for a in meta.authors]) if ext.is_vrm1() else (meta.title, meta.author)
      print(path, result, kinds.count("ARMATURE"), kinds.count("MESH"), len(bpy.data.materials), names)
  ' -- A.vrm B.vrm
  ```

- **R-EDIT-19** [test] `export_vrm` refuses an existing destination and leaves
  it unchanged. The destination never holds a partial file.

  Rationale: The destination may be an earlier deliverable. Blender or another
  tool that finds the file must be able to import it.

## Views (VIEW)

- **R-VIEW-1** [manual] `render` writes a PNG of the open character from the
  front, three-quarter, side, or back, or of several of these views side by
  side, each at the requested size and framed to show the whole character, its
  whole head, or a region (R-VIEW-7) on a plain background. Every view in one
  image has the same scale.

  Rationale: Agents judge edits by comparing the character with reference
  turnarounds. Screenshots of VRoid's window include its editor's panels, cut
  off the feet, and cannot show the side or back. Views at one scale compare
  directly, and one image of every view spares agents reading each view
  separately or installing other tools to tile them.

  Manual test: `just gui-smoke` renders each view alone, and all four in one
  image, after an `apply`. It checks each image's size, that the edges of the
  image and of each view are background, that each view shows the character,
  and that the views in one image share the character's lowest row.

- **R-VIEW-2** [manual: `just gui-smoke` checks that `dump`, `unsaved_changes`,
  and the Framewisp input log are unchanged by rendering and by drawing
  thumbnails] Rendering and drawing thumbnails change nothing in VRoid: the
  character, whether it has unsaved changes, and what VRoid's editor shows stay
  as they were, and they send no pointer or keyboard input.

  Rationale: Agents render between edits to check them. A render that changed
  the character, gave it unsaved changes, or changed what VRoid's editor shows
  would make an inspection look like an edit.

- **R-VIEW-3** [test] `render` and `thumbnails` refuse an existing destination
  and leave it unchanged. The destination never holds a partial image.

  Rationale: The destination may be an earlier image an agent is comparing
  against, and a reader that finds the file must be able to use it.

- **R-VIEW-4** [manual: `just gui-smoke` draws the thumbnails of a Hairstyle
  and an Outfit category and checks the image size and that `items` lists in
  the result exactly the category's `items`; compare a few cells with VRoid's
  item picker in a Framewisp screenshot] `thumbnails` writes one PNG that shows
  VRoid's own thumbnail of every built-in item in a category, each labelled
  with its identifier.

  Rationale: VRoid has no item names, only thumbnails. Without them, an agent
  finds an item matching a reference only by wearing and rendering each
  candidate, which took about 45 minutes for 450 items in an eval.

- **R-VIEW-5** [manual] `render` given a reference image draws it above the
  views, scaled without changing its aspect ratio to fit a row as wide as the
  views and as tall as one view. It refuses a reference that is missing or is
  not a PNG or JPEG image it can read, and then writes nothing.

  Rationale: Agents compare a character with a reference turnaround. With
  both in one image, they compare each view with the reference above it.
  Without this, an agent in an evaluation installed ImageMagick to tile them.
  References found online are often JPEG.

  Manual test: `just gui-smoke` renders the four views under a small PNG and
  a small JPEG reference that it writes itself. It checks the image size and
  that the reference's colours appear in the top row, scaled to fit. It
  checks that a missing reference, a text file, and a truncated PNG are
  refused and that no destination is written.

- **R-VIEW-6** [manual] `render` reports the scale of its views and, given a
  scale, renders at it instead of fitting the character. In renders at one
  scale, view, frame, and size, the floor and the character's centre line in
  body frames, or the neck and head in head frames, stay at the same pixels, so
  renders before and after an edit line up. `render` refuses a scale at which
  the framed part would be cut off, writes nothing, and names the largest scale
  that fits.

  Rationale: The fitted scale follows everything worn, so a hat, an ahoge, or
  a height change rescales the character, and before and after renders no
  longer compare directly. Cutting off part of the character could hide the
  change being checked.

  Manual test: `just gui-smoke` renders a front body view at 0.8 times its
  fitted scale, applies an edit that makes the character taller, and renders
  again at that scale. It checks that the character's lowest row and centre
  column are unchanged, that a fitted render now reports a smaller scale, and
  that the first fitted scale is now refused with no destination written.

- **R-VIEW-7** [manual] `render` given a region, a point in metres from the
  floor under the character and a height in metres, centres every view on that
  point, shows that height, and cuts off what lies outside. Renders of one
  region, view, and size line up, whatever the character wears. The region sets
  the scale, so `render` refuses a region together with a scale.

  Rationale: Agents check small parts, such as boots and gloves, and compare
  the body with a reference while the character wears a tail. A fitted render
  shows the first too small and shrinks for the second, so agents in
  evaluations cropped large renders with other tools and hid the tail around
  each render. Cutting off part of the character is safe here because the
  request names what to show.

  Manual test: `just gui-smoke` renders the front and side of a region around
  the feet. It checks the reported scale, that the feet stand at the row the
  region puts the floor at, that they stay at the same pixels after an edit that
  makes the character taller, and that moving the region to the character's
  right or forward moves them by that distance.
