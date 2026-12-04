# The review rubric

*Product designer. Applies to every integrity review (before every release of a product people use) and to every prototype or interface
change that goes to the project lead. It is the visual counterpart of "tests must pass": a screen is not done until its rendered evidence
and these answers exist.*

## 1. Instruments (a review without these is not a review)

- A **full browser with GPU-backed rendering** (Playwright with the flags `--enable-gpu --use-angle=d3d11 --ignore-gpu-blocklist`), loading
  the real data. The in-app browser and Playwright's default headless mode do not show what a person sees on the map (blocked data files,
  software rendering).
- Real input: click, drag, hover, type, keyboard, touch, play. Video and trace recorded.
- Widths: 1440, 1024 x 768, 375 x 812. Both languages. Both the first load and a warm load.
- Served pages are opened only through the address their readers use: the members' site on the LAN address (port 8443). Recordings of real data stay under `PGDT_state/design/`.

## 2. The perception statement (required in every record)

Two lists: **perceived** (rendered and data-loaded; motion; sound) and **not perceived**. Any gap on something a person will look at goes to
the Lead the same day and is never folded into a pass. A check taken "on mechanism" is a gap, not a pass.

## 3. Per screen: four questions, written down

1. **Where does the eye land first?** (name the element)
2. **What can a first-time member decide in five seconds?** (a decision, not a description; "nothing" is a valid answer)
3. **What is noise?** (elements that do not serve a decision on this screen)
4. **Does it belong?** One design system, one navigation, one voice (section 4).

## 4. Integrity checks (a screen that fails one is a finding even if it passes alone)

| # | Check | Fails when |
|---|---|---|
| I1 | One shell | a page or module has its own header, banner, language control or navigation |
| I2 | One type system | a second font stack, a size outside the scale, a weight above 700, non-tabular numbers in a column |
| I3 | Colour means state | a colour is used for decoration; `neg` or `pos` appear for anything but the sign of net flow; the loudest colour on the screen is a permanent notice |
| I4 | One component, one look | the same job (layer row, chip, caveat fold, table) is drawn two ways |
| I5 | Spacing and shape | a value off the 4 px scale, a second radius family |
| I6 | The four regions | an analysis module adds or drops a region, or a control sits in the wrong region |
| I7 | State is visible | a panel does not say what it shows (variable, unit, range, and on internal builds the run); the Time region disappears |
| I8 | Language | text on screen in the wrong language; a language change resets state; a language control that differs from the shell's |
| I9 | Targets and keyboard | a control smaller than the floor; a focus ring missing; a pointer-only function |
| I11 | A fixed scale | a legend's values change as the cursor moves, unless the labelled toggle is on |
| I10 | The five-second test (section 3) has an answer other than "nothing" on the first screen of every module |

## 5. Interaction and motion

- Run the linked-state tests L1 to L15 (`information-architecture.md` section 6.3) and any module's own.
- For each control: does it respond within 100 ms (a state change you can see)? Does a long operation show a skeleton and keep the previous frame?
- **Play:** measure the frame rate on a GPU-backed run and note the main-thread gaps. A drop is a finding. Software-rendering numbers are reported as an
  instrument note, not as the product's.
- Transitions: panel open and collapse, route change, map jumps. Read sampled video frames, not only the end state.
- Media: grid has none. If a release adds any, it starts and advances, and audio is checked by playback and transcript with the limit stated.

## 6. Severity

| Level | Meaning |
|---|---|
| Blocker | A person cannot do the main task, or the screen contradicts a claim or a caveat |
| Major | A first-time member is misled or stuck; the system is visibly broken (a page that does not belong) |
| Minor | Polish: spacing, alignment, a tooltip |

## 7. The record

`PGDT_state/design/integrity/<release>/` holds `SUMMARY.md` (verdict, perception statement, the ten findings ranked with one screenshot
each, what works), `rubric.md` (answers per screen), the videos and traces, and the walk scripts. Findings that touch a claim, a figure or a caveat go
to the product manager and the Validator before any mock-up shows a change.
