# Magic-Instrumental

## 5.0.0 · Microphone Follow-up for guitar

Open a timed score and choose your guitar part. You can use speakers. Turn on **연습 → 맞춤형 악보 Follow-up** and allow microphone access. Press **재생** to start. If the backing pauses, play the displayed note or chord to continue at the same speed. **대기 취소** cancels automatic resumption. A manual pause always needs a manual restart. **마이크 끄기** releases the microphone.

For GP3/4/5, the player compares measured frequencies with the part's sounding notes, including tuning, capo and key changes. It waits through rests and tied notes. After about 0.4 seconds of missed attacks it returns to the missed onset. For PDF and other scores without usable notes, the first detected pitch arms a 0.55-second gap detector at normal speed. Slower practice allows a longer gap. This mode can stop at written rests and cannot check the written pitch.

Follow-up starts off. Microphone input is analyzed locally, never saved or uploaded. The detector estimates and removes speaker leakage using local playback as a reference. Very loud or reverberant playback, overlapping notes, other instruments and bends can still cause errors. Reduce the backing volume or move the guitar closer to the microphone. Use the HTTPS player for browser practice. Follow-up is unavailable in Session.

## 4.2.0 · Guitar techniques and per-song score reset

- On desktop, choose **음원**, **분리**, **연습** or **저장** to display one group of tools. Each tab retains its settings and scroll position. When the tabs have focus, use the left and right arrow keys to switch.
- The web player groups controls under **파일** (open a practice file), **음원** (choose a mix), **연습** (speed, key, volume, count-in and loops) and **합주** (Session). The transport stays above the tabs. During a Session the leader controls playback.
- Open the original GP3/4/5 file for slide direction, legato, hammer-ons, pull-offs, bends, grace notes, muted notes, ties and section names. Layout and complex effects can differ from a dedicated viewer. For an exact printed layout use a PDF exported by that viewer.
- Review the timing and export a new **.magic** from the **저장** tab for the web player. Existing archives keep their original images. Handwriting stays with its original page layout.
- **악보 초기화** in the desktop score tools disconnects the current song, clears the preview and starts a fresh analysis history for every part. It keeps the original score and audio, mixes, ink and old timing files. Reconnect explicitly with **PDF / GP 열기** or **다시 찾기**. Imported archives are unaffected.

## 4.1.0 · Palm rejection and online rehearsals

- Open **필기 수정** (Edit annotations) to write with a stylus. The player ignores touch while it detects the pen. Enable **펜 전용** (Pen only) to disable finger drawing at all times. [Drawing with a stylus](#drawing-with-a-stylus)
- Before the next [Session](#session-mode), everyone needs web player 4.1.0 or later. The leader creates a new room and sends a fresh invite code or QR code.

**Desktop versions 3.6.1 and earlier require the [new standalone updater](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases/download/v5.0.0/Magic-Instrumental-Updater.zip) once.** On 3.6.2 and later, use the usual in-app update. [Update guide](docs/UPDATING.md)

## 4.0.0 · Practice controls and system appearance

Use **음원** for files, **분리** for instrument choices, **연습** for practice controls and **저장** for exports and Session. Only the selected tab is shown. Switching tabs keeps playback and your settings intact. A narrow score pane uses shorter labels and icon buttons with tooltips. The web player stacks the count-in selector below its label when the two no longer fit.

New profiles follow system appearance. Saved light or dark choices stay fixed. Select **시스템 설정** next to the palette in the Windows or macOS app, or in **Palette → 화면 모드** in the browser on desktop, Android, iPhone and iPad. Each mode keeps its own color overrides.

<details>
<summary>Earlier releases and feature notes</summary>

## 3.6.2 · Follow repeats and Coda at a fixed tempo

Open the original PDF or GP and choose **악보 사전 분석 → 마디 진행 → 고정 BPM**. Clear **기존 마디 시간표 유지** to recalculate a saved plan. Both BPM modes assign time to performed visits after resolving repeats, D.C., D.S., Coda and Fine. A six-bar score played as `1-4,2-3,5-6` lasts 16 seconds at 120 quarter notes per minute in 4/4.

With **PDF 마디선·반복 기호와 입력 박자 사용** checked, the app reads available navigation signs and repeat dots directly from the PDF and applies a single meter. For scans or complex endings, check the result and supply MusicXML or enter the performed order under **연주 순서 직접 보정**. Retiming an existing `.magic` preserves its saved visits and skips. To restore missing repeats, analyze the original and export a fresh file for the web player.

**Upgrading from 3.6.1 or earlier?** Close the app, extract the [new updater ZIP](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases/download/v5.0.0/Magic-Instrumental-Updater.zip) separately and run its `update.bat` (Windows) or `update.command` (Mac). Select the existing app folder containing `start` and `targets`. This is a one-time step because the old updater cannot install subpackages. Updates from 3.6.2 onward work inside the app again.

## 3.6.1 · Set a fixed BPM in an opened .magic file

On Windows or macOS, open a `.magic` file and click **고정 BPM** beside **시간표 · 보정** above the score. Enter the original quarter-note BPM and the first score beat in seconds. Check the displayed times, then save.

- For older files, confirm the uniform meter under **공통 박자**. New source exports can retain the quarter-note count of each performed bar, including pickups and meter changes.
- Saving recalculates the remaining measures in performed order across all parts and updates the metronome. It keeps repeats, skipped measures and the signed start correction. It replaces individual timing adjustments.
- The original archive stays intact. Use **PC·태블릿으로 가져가기 · .magic 저장** to save a copy for another device. The web player follows the edited timing. Fixed-BPM editing is desktop only.

## 3.6.0 · Change PDF measure timing

Open the original PDF and recording in the Windows or macOS app. Go to **악보 사전 분석 → 마디 진행**. Changing the mode clears the reuse checkbox. To edit values in the current mode, clear **기존 마디 시간표 유지** yourself.

- Choose **고정 BPM** for a known quarter-note tempo or **전체 길이 맞춤** to divide the span from the first beat to the recording end by the performed beat count. Trailing silence affects the average.
- Use **PDF 마디선·반복 기호와 입력 박자 사용** for one meter and PDF navigation signs. Clear it to use linked notation for changing meters and endings.
- The signed start correction carries over. Previous per-measure edits stay with the old timeline. Check the new result in **시간표 · 보정** and export a new `.magic` for the web player.

## 3.5.9 · Guitar Pro timing and page numbers

Open the original GP on Windows or macOS and choose **악보 사전 분석 → 마디 진행**. The default matches written pitches to the recording before playback. For a steady track, choose **고정 BPM** and enter the quarter-note BPM and first downbeat in original seconds. **전체 길이 맞춤** derives an average tempo from the time between that downbeat and the end of the recording. Both use the performed beat count, including repeats and meter changes. Trailing silence affects the average. Drum parts offer both BPM choices.

Changing modes turns off timeline reuse and carries over the signed start correction. Check individual edits after recalculation. Use **시간표 · 보정 → 세부 설정 · 초 단위** to adjust the start. The update also fixes garbled dashes around page numbers. Reopen the original GP and export a new `.magic` file for the web player. Existing files retain their embedded images.

## 3.5.8 · Guitar Pro chord names and Japanese lyrics

Open the original GP3/4/5 score on your computer and run pre-analysis again. Chord names appear above the staff and lyrics follow note attacks. Unspaced Japanese lyrics use approximate character groups. For precise placement, separate sung units with spaces in the original file. Prepare the score on a computer with Japanese font support.

Automatic reading tries UTF-8 first. If text looks wrong, use the encoding selector beside the part name to choose UTF-8, Japanese CP932, Korean CP949 or Western CP1252. Each encoding has its own score cache. Export a new `.magic` file to see these changes in the web player. The options icon now remains visible on customized dark backgrounds.

## 3.5.7 · Double-tap controls in the web player

Tap a button twice on a phone or tablet without zooming the page.
With the step set to one measure, tapping **다음** (Next) twice moves forward two measures.

## 3.5.6 · Play and move by measure over the score

Choose **옵션 숨기기** (Hide options) or **악보 화면 채우기** (Fill score view) on desktop or web.
The middle button toggles playback. The other two move backward or forward by the measure
count set in the options. Reopen options for **처음으로** (Restart). Press Esc or **악보 화면 복원**
to return to the previous layout. In Session, the leader controls playback and navigation.

Use the gear beside the palette to choose a corner and set transparency from 0 to 80%.
Defaults are bottom right and 25% transparency. Desktop and browser preferences are saved separately.
Both offer 50%, 60%, 70%, 75%, 80% and 90% zoom. The web uses fit width as 100%.
Desktop percentages use the original page size and fit width remains a separate choice.

## 3.5.4 · Scroll the controls out of view

Hide the options, then move the **화면** (Page) slider on the web or the outermost scrollbar in the desktop app.
The playback controls and score toolbar scroll up with the page. Scroll back to the top to use them again.
The scrollbar inside the score moves through the music independently.

## 3.5.3: clearer measure-range controls

The measure-loop checkbox now has its own row. Desktop and web place loop activation,
start/end measures, and the per-repeat drum count in that order. The web section title
sits above the controls, keeping labels and checkboxes aligned on small screens.

## 3.5.2: a compact practice header

The metronome sits to the right of the logo, above the score divider of the expanded layout.
It stays at that position when options are hidden and remains in the web fullscreen header.
Its icon switches clicks on/off. Click its BPM to open
tempo, meter, first beat, volume and audio-link settings. Disable linking there for standalone use.
The sliders icon to the left of the logo hides or restores practice options; the palette icon beside the
theme switch opens screen colors. Narrow web layouts also use an icon for the theme switch.
Menus start closed; use Escape or Close to dismiss them, or click outside on the web.
Opening and closing settings preserves playback and the score position.
On the first web visit, a short overlay highlights the options icon. Acknowledge it or press Escape
to remember dismissal in this browser. Replay it from the footer. Clearing or blocking browser
storage can show the guide again.


## 3.5.1: separate page and score scrolling

After **옵션 숨기기** (Hide options), the right edge shows two sliders:
**화면** scrolls the whole page; **악보** scrolls only the score and turns off automatic following.
Turn **자동 따라가기** back on to return to the current measure. The page now stays at the bottom
when reaching the version and update controls. Desktop and landing changes are version-only.

## 3.5.0: measure correction and compact annotation viewing

On desktop, open **Timeline / Correction** for a source score or an existing `.magic`.
Choose one performed measure, that measure through the end, an inclusive range, or all measures.
Skip falsely detected measures, optionally closing their time gap by advancing later cues and the end.
Alternatively move a selection earlier/later: one step defaults to one measure (the first selected
measure's current duration), with a beat option based on the current metronome BPM and denominator.
The whole selection moves by that same duration. Overlapping cues are rejected. Compare before/after,
undo, then save; Cancel discards the draft. Existing seconds/offset/page controls are under the
advanced seconds submenu (imported page geometry stays read-only).

Imported timing changes are kept locally, shared by every instrument part, and included when saving
an edited `.magic` copy. Audio and original score bytes stay intact. Detailed score timing editing is
desktop-only; the web player plays the corrected file.

Desktop and web now default to annotation **View** mode, with editing tools collapsed. Choose
**Edit annotations**, then **Done**, to show/hide tools without hiding strokes. Drawing suppresses
selection, image drag and touch callouts; View or the Move tool allows ordinary scrolling.
Unsaved web ink keeps its save button visible in View mode. Complete the download before closing.


When PDF recognition cannot be mapped to its printed bars and no separate GP/MusicXML source is available, keep a provisional PDF-bar timeline using the entered tempo and meter. Review start times, pages, offset and end in the timeline editor. Unresolved repeats follow printed order provisionally; correct the performed route in pre-analysis settings. Recognition files and existing reviewed timelines remain intact.

**Web score view:** The viewing area adapts to the window and toolbar height. **Fit width** fills the available width. Choose **Fill screen with score** (악보 화면 채우기) to expand the score across the browser viewport, and use **Restore score view** (악보 화면 복원) or Esc to return. Page proportions, zoom and following settings are preserved; existing `.magic` files work without re-export.


Choose foreground (text) and background colors separately for light and dark mode using the **palette icon** beside the theme switch on desktop or web. Desktop previews are saved with **저장**; web changes apply and save immediately. Reset affects only the selected mode. Preferences stay on each PC/browser and do not recolor the score.

Adjust the metronome in 0.1 BPM steps after importing a score. For a recording with a different intro, pause on its downbeat and set the first beat at that position. Tempo edits keep this anchor.

</details>

Separate vocals, guitar, drums, bass or keyboards on your computer, choose a score or Guitar Pro part, then practise at your own pace. The desktop app for Apple Silicon Macs and Windows saves the original mix, selected audio versions and the score in one `.magic` file. Open it in Magic Player on a computer, phone or tablet to choose what to hear.

Current version: **5.0.0** · Mac / Windows / web player

[Official site and downloads (Korean)](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/) · [Open Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/) · [한국어 / full beginner guide](README.md) · [Web player guide (Korean)](web_player/README.md) · [Changelog](CHANGELOG.md) · [Developer guide](CONTRIBUTING.md)

![Desktop app with a project-authored GP study](docs/images/desktop-light.png)

With options open, the large **재생** (Play) button is on the left of the transport row at the top, beside seek, the clock and the audio selector. The restart button remains in the left panel. The whole row stays visible while scrolling the open options sidebar. With options hidden, the row scrolls with the page. Choose **저장** in the sidebar to reach the save buttons. Drag the divider to widen the score. When preparing an original PDF/GP, press **준비 도구 접기** in the score panel to hide the setup controls and make the page taller, then press it again to restore them. If the setup controls do not all fit in a small window, scroll within their area. Imported `.magic` scores automatically use compact controls with part selection visible. On a phone, open your .magic file first, then tap **재생 조절로** for playback controls or **악보로** for the score.


**Score start sync:** open **시간표 · 보정** and adjust **악보 시작 싱크 · 전체 보정**. Positive seconds delay the score; negative seconds advance it. For a two-second drum intro, enter `+2.000`. Input precision is 0.001 seconds; arrows step by 0.01 seconds. Check the first-measure preview and Save. Reset returns this additional offset to zero; Cancel discards edits. All measures and the score end shift together without changing audio or playback speed. Newly exported `.magic` files preserve the offset for every GP part on desktop and web. Re-export older files from the original project. Metronome origin remains a separate setting.

## Install and open

Download the [5.0.0 installation ZIP](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases/download/v5.0.0/Magic-Instrumental-5.0.0.zip) and fully extract it. Double-click `install.command` on Mac or `install.bat` on Windows. Wait for completion. For everyday use, double-click `start.command` or `start.bat`.

**On first launch on Mac**, double-click `install.command`. If macOS blocks it because it cannot verify the developer, first confirm that the ZIP came from this project's official release. Open **Apple menu → System Settings → Privacy & Security**, scroll to **Security**, and choose **Open Anyway** for that file. Confirm when prompted. If macOS later blocks `start.command` on its first launch, repeat these steps for that file. [Apple's guide in Korean](https://support.apple.com/ko-kr/102445)

The installer prepares Python, dependencies, FFmpeg, Audiveris, Java, English OCR data and GP engraving tools without a preinstalled Python or administrator access. All project packages live in an external virtual environment. An internet connection is needed for initial setup and model downloads. Supported desktop targets: macOS 14+ Apple Silicon and Windows 10/11 x64. The interface is Korean.

## Update without moving your songs

**Upgrading from 3.6.1 or earlier?** Close the app, extract the [new updater ZIP](https://github.com/jeongwoo-gobroad/Magic-Instrumental/releases/download/v5.0.0/Magic-Instrumental-Updater.zip) separately and run its `update.bat` (Windows) or `update.command` (Mac). Select the existing app folder containing `start` and `targets`. This is a one-time step because the old updater cannot install subpackages. Updates from 3.6.2 onward work inside the app again.

**For later updates**

At startup, the desktop shows your current version and checks the latest stable release in the background. When available, use **변경 내용** (release notes) and **종료하고 업데이트** (close and update). The updater waits for the app to exit, then preserves your files and settings. Reopen with `start` after completion. Offline checks never block practice, and **다시 확인** retries. Finish any analysis/export before updating. Nothing installs automatically.

Close the app, then double-click **`update.command` (Mac)** or **`update.bat` (Windows)** in your existing app folder. Wait for completion and use the same `start` file. The updater checks required tools in your existing external environment automatically.

Recordings, scores, processed instrumentals, reviewed timings, models, `.magic` exports and personal settings stay in place, including separately selected cache folders and their saved locations. Do not delete the old folder. Internet is required. If interrupted, run the updater again to recover and retry. Developer Git checkouts are not updated by this tool. [Detailed steps (Korean)](docs/UPDATING.md)

### Using earlier recordings and mixes

**3.2.0 always includes the original mix when saving a `.magic` from the desktop, alongside the separated versions you select.** You do not need a different file for each instrument. The save dialog shows **원곡 1개 + 분리 음원 N개 · .magic 파일 하나** (one original mix plus N separated versions in one file). The web player's **원곡 선택** (select original) button makes comparison easy. The playback selector still lists only stored audio, and the separate audio/score cache-folder settings remain available.

Check two or more **없는 반주** (without this part) options to prepare the individual versions plus one combined backing track. For example, vocals and guitar also produce **(보컬 + 기타) 없는 반주**, selected initially. The parentheses mean both parts are removed from the same track. Sequential separation needs extra processing the first time; a verified completed combination can be reused.

Old recordings, scores, reviewed timings and `.magic` files stay usable. An older file containing only separate vocal-removed and guitar-removed versions has no jointly removed track. Prepare that combination from the original recording, then export a new `.magic` including it; score reanalysis is unnecessary. Files containing combined tracks require desktop/web player **3.0.2 or later**.

On Windows, the key controls become available as soon as the first instrumental is ready. Cancelling an analysis or separation also stops its helper processes. Completed instrumentals remain available on the next launch.

## Your first practice session

1. Put a lawfully obtained recording into `targets/`.
2. Refresh the list, choose the song, open **분리** and check one or more options under **준비할 음원**, then press **체크한 음원 준비**. Matching recording bytes, model and settings reuse verified cached results.
3. Open a PDF or GP3/GP4/GP5 score. For GP, choose the instrument **by name**; no companion PDF is required.
4. Choose score zoom and panel width, run score pre-analysis, then review the timing.
5. Play at 0.25–2× speed, change the instrumental key by ±12 semitones, jump by measures or repeat a selected range. Optional drum counts and the independently adjustable metronome follow the original-media clock.
6. In **저장**, press **PC·태블릿으로 가져가기 · .magic 저장**. The original mix is always included; select additional prepared audio versions, the initial option and audio quality, then press **저장 위치 선택…** (choose save location). Open the saved `.magic` in the tablet player. GP-derived files include every part's rendered pages and a shared timing reference, so mobile playback requires no score recognition or GP software.

Applied desktop key changes are included in every exported audio version, including the original mix. The embedded original is a playback copy encoded at the selected quality, not a byte-for-byte backup of the source file. The web player can add another ±12 semitones; the default is zero additional shift. Original printed notes/TAB are not transposed.

**New exports use MP3 at 256 kbps by default.** In **한 곡을 .magic 파일 하나로 저장** (save one song in one .magic file), **원곡 · 항상 포함** marks the original mix. All prepared separated versions start checked under **함께 담을 분리 음원**; select-all and clear-selection affect only these additional versions. You can save just the original mix, or choose it as the initial audio. **음질** offers MP3 at 128, 192, 256 or 320 kbps, and **WAV · 무손실** (lossless WAV). The desktop remembers the confirmed quality and asks before replacing an existing export. MP3 reduces embedded audio size; the reduction in the whole `.magic` depends on the score pages and other contents. Playback still decodes the audio, so a smaller file does not guarantee lower memory use.

Existing `.magic` files containing WAV remain playable and are never converted automatically. Use **web player 3.0.2 or later** for files containing combined removal tracks; older MP3/WAV formats remain supported. Follow the [web update steps below](#home-screen-installation-and-web-updates), then check the footer version before choosing your file.

**Measure highlighting is on by default.** PDF and GP scores show a green outline and light translucent fill over the whole current measure. Use **마디 강조** (measure highlight) on the desktop or web player to hide it immediately or show the current measure again without reanalysis. The desktop app and each web browser remember their own choice across songs and parts, including Session use.

Automatic following stacks PDF and GP pages vertically and centers the active measure in the score viewport. Nearby forward moves between systems and pages are smooth. Moves longer than the viewport height, explicit seeks, repeats and coda jumps return promptly to the target without scrolling through intervening pages. Blank space above and below the score lets the first and last measures reach the center too. Simultaneous staves stay together; lower the zoom if a full score is taller than the viewport.

How much upcoming music is visible depends on zoom, viewport height and the original page margins. The next system or page may still be outside the viewport. Reduce zoom or give the score more vertical space; on desktop, try **한 페이지** (fit page) or fold the preparation controls.

On the desktop, scrolling or turning pages manually disables following. Turn **자동 넘김 · 스크롤** back on to center the current playback measure immediately; the web control is **자동 따라가기**. Saved measure positions keep centered following available after zooming, resizing or folding the preparation controls without reanalysis. Highlighting remains independent. Measure numbers and repeat visits continue updating with either setting off, and resuming following while paused does not start audio.

**If highlighting is on but an older analysis has no measure positions:** open score pre-analysis and select **기존 마디 시간표 유지 · 화면 이동 경로만 분석** (keep the existing measure timeline and rebuild only the display path). This adds measure positions while preserving your corrected timings. It does not rerun note recognition or audio alignment, and the original score stays unchanged.

**We recommend Guitar Pro scores in `.gp3`, `.gp4` or `.gp5` format.** The app reads notes and measures directly from these files and lets you choose a part by name.

**If you have MusicXML:** use **MusicXML 선택** in the analysis dialog to choose `.musicxml`, `.mxl` or `.xml`, or place a file with the same name beside the PDF. The app checks the explicit source, matching file, reviewed source, verified previous recognition and genuine PDF MusicXML attachment before running Audiveris. Watermark XML is not musical notation. Errors in a supplied source remain visible; the app does not silently replace that source with measure/BPM estimates. **마디 진행** offers automatic selection, estimated note/audio alignment, fixed BPM and duration fitting. The explicit printed-bar option bypasses companion files.

**PDF full scores and combined notation/TAB:** enter quarter-note BPM, meter and lead-in, then run score pre-analysis. In automatic mode, when no supplied MusicXML is available and OMR recognition fails, the app can read shared measure boundaries directly from 4-, 5- and 6-line staves and estimate timing from your settings. Review the estimated timing. The original full score stays together, with no part separation or TAB numeral-to-pitch transcription. Choose a zoom that fits the simultaneous staves.

An automatic alignment fallback may follow printed order. Fixed-tempo PDF timing checks navigation signs and flags ambiguous routes for review. Incomplete notation commands require a correction or an explicit route. Pickups, meter changes and tempo changes need timing review. Existing note/audio alignment still requires Audiveris or corresponding MusicXML/GP and does not guarantee full-score or TAB transcription. PNG/JPG/JPEG score images are not direct inputs. Image-only or scanned PDFs can fail because of resolution, skew, blur or ambiguous system grouping. GPX and GP6/7/8 are currently unsupported. GP drum parts use fixed-BPM timing.

**If repeat/coda behavior changed after an update:** reopen the score. When the latest result is an unreviewed automatic fallback from an older analysis policy, the app reconnects an earlier reviewed timeline for the exact same audio and PDF if one remains available. Otherwise run score pre-analysis again. Previous recognition sources are reused only when their contents match the saved analysis. Existing files, reviewed timing and explicit routes are preserved. Save a new `.magic` after changing the timeline so the tablet receives the correction.

**If following does not resume when you turn it back on:** update to 3.0.0 or later. Existing measure positions support centered following at the current zoom and viewport size; this viewing change alone requires no new `.magic` export. Use **악보 사전 분석 → 기존 마디 시간표 유지 · 화면 이동 경로만 분석** only to add missing positions to an older analysis. This preserves reviewed timing without rerunning note recognition or audio alignment. To reread repeat/coda signs, clear that checkbox and run full analysis. A combined timing/scroll job switches to the new result only after both stages succeed.

**Desktop metronome alone:** uncheck ‘음원과 연동’ (link to audio), then press ‘메트로놈 켜기’ (turn metronome on). No song is required. The settings panel shows guidance and status for standalone playback, waiting for audio, linked playback, or other waiting states; mute and zero volume are also indicated.

[Open Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/) in your browser, select **.magic 파일 열기** (open a .magic file), then choose the file you prepared on your computer. The picker may show other file types. If you select an unsupported file, the player displays an error.

**If file opening stopped responding in iPad Chrome or the home-screen app:** follow the web update steps below and check that the footer shows **3.2.0 or later**. Selecting a file shows loading progress. Wait for the song title, duration and score, then press **재생** (Play). If audio preparation fails, the loaded song stays available so you can press Play again. Existing files need no rename or new export for this correction.

**If the song and score open but your iPad remains silent:** update the web player to **3.2.0 or later**. Supporting browsers receive an explicit music-playback audio-session request when you press Play, enable the metronome, or press Session Ready. The file-loading correction from 2.4.6 and the playback-session setup introduced in 2.4.7 remain in place. If sound preparation fails, press Play or Session Ready again without reopening the file; the selected part, playback position and practice settings stay in place. Returning from another app does not restart playback automatically. Check the device volume and selected audio output as well.

### Home-screen installation and web updates

Open [Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/) and install it **from the player screen**. If you start on the [official site](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/), follow the player link first. If you already have Magic Player installed, keep using the same icon.

| Device and browser | Add the player |
|---|---|
| Chrome on Windows or Mac | Choose **⋮ → Cast, save, and share → Install page as app** or use the install icon in the address bar. |
| Edge on Windows | Choose **… → More tools → Apps → Install this site as an app**. |
| Safari on Mac | On macOS Sonoma 14 or later, choose **File → Add to Dock → Add**. |
| Safari on iPhone or iPad | **Share → Add to Home Screen → Add**. Open **More** if needed and enable **Open as Web App** when offered. |
| Chrome on iPhone or iPad | **Share → Add to Home Screen → Add**. If the option is missing, open the same player URL in Safari and add it there. |
| Android Chrome | **⋮ → Install and create shortcuts → Install**. Some versions label the action **Install app** or **Add to Home screen**. |

While online, open the player from its **installed icon** and wait for **오프라인 준비 완료** (offline ready). Download your `.magic` files to the device separately for offline solo practice. Session requires an internet connection and sends only files you explicitly share. On iPad, install from the browser and use **.magic 파일 열기** inside the player. Keep the player visible during practice because switching apps pauses playback. [Detailed steps and official help (Korean)](web_player/README.md#웹-앱-설치하기)

**From 2.4.8**, the player checks at startup, on returning to the foreground and on reconnecting. You can also press **업데이트 확인** (check for updates). When a new version is ready, **업데이트 적용 · 다시 열기** (apply update and reopen) appears. The practice screen stays open until you choose to apply it. Wait for file loading and audio preparation to finish, stop playback, turn off the metronome and leave Session. Save any annotations with **필기 포함 .magic 저장** before applying. **Select your .magic again after the screen reopens.** You can apply a downloaded update offline. If a check fails, reconnect and check again.

**For the first upgrade from 2.4.7 or earlier**, open the existing home-screen app online so it can receive the update, then refresh or fully close and reopen it. Confirm **3.2.0 or later** in the footer. If you use a browser tab, perform the same steps there. Older screens do not have the new update buttons; reinstalling the home-screen app is not required. [Web update steps (Korean)](docs/UPDATING.md#웹-재생기-업데이트)

**To use the mobile metronome alone, uncheck ‘반주와 함께’ (with accompaniment), then turn it on.** No song file is required. With that box checked, clicks wait until the accompaniment plays; the header shows the waiting state.

## Session mode

**Everyone needs web player 4.1.0 or later.** You cannot reuse rooms or invite codes from the previous relay. Create a new room for up to **16 people including the leader**. A room stays open for up to **four hours** from creation.

Open the web player from the desktop's **Session 모드 · 함께 연습하기** button, or directly on PC/iPad/Android. The leader opens a `.magic`, enables leader mode and shares the eight-character invite code or QR. Once the leader shares the all-part GP bundle, members can use **리더 파일 받기** in the song panel as soon as they join, before anyone presses Ready. Members can also open their own file. Each player selects a part and presses **합주 준비** (Ready). Cancelling Ready stops playback. Only the person who cancelled needs to press Ready again. When everyone is ready, the leader can resume playback.

The leader can press Ready while uploading. Members without a song can select **리더 파일 받고 준비** to open the shared file and become ready in one step. If the transfer temporarily slows the connection, keep the player open. Readiness returns automatically when the connection stabilizes.

When the leader presses Play, the default relay schedules a start **3–10 seconds ahead** based on the slowest device’s round-trip time and how much it varies. Devices acknowledge the proposed start time automatically. If any device fails to respond in time, the relay cancels the start. Keep the player visible and connected. There is no extra button to press.

Only the leader can play, pause and seek. The leader changes speed, key, count-in and loop settings while paused. Each participant controls their score part, zoom, volume and metronome. Check for speaker or Bluetooth output lag before rehearsing. The player cannot automatically compensate for it. Opening Session pauses the desktop player. Leaving Session restores the solo interface. Offline practice works with local files in solo mode.

### How Session uses your files

The default [ChatGPT Sites relay](https://magic-instrumental-session.xoild.chatgpt.site) runs independently of the web player. It uses serverless D1 storage for room state and R2 for shared files. The Raspberry Pi has been retired from all routes, including failover. Version 4.1.0 resets stored addresses and invitations for the former server to the new default. Everyone should update the web player and start a new room. A different compatible relay explicitly configured by a developer remains available. To return to the default relay before joining a room, choose **중계 서버 주소 → 기본 서버로 복원** (Relay address → Restore default server).

- **Open your own file** to keep audio and scores on your device. Use files made from the same original recording with the same duration. Your scores and mixes can differ. The relay uses a recording fingerprint and duration to match songs, along with nicknames and Session status to coordinate playback.
- **Share a file** only if you have permission. The leader can select **내 GP 전체 파트 파일 공유** to upload an all-part GP `.magic` file up to **1 GiB**. Closing the room as leader deletes the server copy. If the connection ends unexpectedly, access expires and cleanup follows. Copies already received by members stay on their devices.

**GP numbers appearing as black boxes on Windows:** update to v2.1.1 or later, reopen the GP file and run score pre-analysis. GP digits and labels are now stored as vector outlines. Export a new `.magic` to replace previously rendered pages. Original media, GP files and earlier reviewed timeline files are retained.

## Audio choices and desktop import

Check vocals, guitar, drums, bass or keyboards **alone**, the mix **without that instrument**, or the original recording. Piano and synthesizer outputs are also offered separately. Checking both the vocal-free and guitar-free choices prepares both individual versions and one actual vocal-and-guitar-free backing track, **(보컬 + 기타) 없는 반주**, selected initially. **전체 선택** checks all 15 base preparation choices and also prepares their complete removal combination; **선택 해제** clears them. Each new combination removes targets from successive residuals, so it can require extra model runs. Verified completed choices and combinations are reused.

Versions prepared at different times are collected for the same original file. Preparing vocal removal today and isolated guitar later still lets you include both in one `.magic`, while their verified caches remain available. Identity follows the complete source-file contents: renaming or moving the file does not make it a new recording, but editing or re-encoding it does. Use **저장된 음원 불러오기** to refresh the available cache choices. Existing `.magic` files are unchanged; add missing audio by saving a new file from the original project.

To reopen a previously prepared recording, select it and press **저장된 음원 불러오기**. This verifies saved audio without running a model. The top **재생 음원** selector lists only currently available cached entries for the working song, or choices actually stored in the open `.magic`. Checking a preparation option does not add it to this playback list. A model may save other parts during the same run; those actual cached outputs can appear even if their checkboxes are unchecked. When the current choice is the only available item, its name remains visible with selection disabled. If that cache disappears but another item remains, you can select the remaining audio. Switching pauses playback and retains original-media position, speed, applied key and measure-range settings; press Play explicitly to continue.

On desktop, open **상세 옵션** (details) directly below **처리 내역 보기** (processing history). Use **폴더 선택…** (choose folder) or type a full path in **음원 캐시 폴더** (audio cache folder) and **악보 분석 캐시 폴더** (score-analysis cache folder), then press **저장** (save). The default is the existing `processed` folder; saved choices persist across restarts. Expand **현재 곡에 사용 중인 파일 보기** (files used by the current song) to see actual file paths, with **복사** (copy) and **폴더 열기** (open folder).

New preparation and cache discovery use the selected locations. Existing results are not moved or deleted, and the currently open audio and score remain available. Choose the previous folder again to reuse its results. Imported `.magic` audio and pages stay together under the audio cache; they do not run score analysis. [Folder-change steps (Korean)](docs/USER_GUIDE.md#캐시-저장-위치-확인과-변경)

On desktop and web, **옵션 숨기기** collapses the left options sidebar to make room for the score. Playback and audio choice controls remain available. **옵션 펼치기** restores the sidebar; each app remembers its own preference.

Automatic recommendation uses **Leap Xe for vocals**, **SW six-stem for guitar/drums/bass/piano** and **MVSep Mega for keyboards/synthesizers**. Keyboards cover piano, organ and related key instruments; synthesizers are a separate experimental category that may include synth bass, pads and electronic percussion. These overlapping outputs are listening alternatives and must not be summed as disjoint stems. HyperACE and deux remain selectable. To reuse an older vocal cache, choose its original model and memory setting. A new model requires its own first calculation. [Selection evidence, conditions and model terms](docs/SEPARATION_MODELS.md). Application GPL terms do not grant model-weight permissions.

Use **.magic 연습 파일 열기** on desktop, or place the file in `targets`. Desktop validates and caches the actual archive, then displays its stored pages/timings without recognition or inference. Choose included audio and GP parts independently. Applied export pitch is already baked in; **추가 키** starts at zero. Imported score reanalysis, timing edits and creating a new `.magic` require returning to the original project. The imported file can be transferred unchanged; current audio can be exported as WAV/FLAC.

Exports store shared scores/timing once and each checked audio option separately, with MP3 256 kbps as the default. Files with a combined removal use format 5; files with only base choices keep format 4. The web player decodes the active option on demand. Switching pauses at the same position. In Session each participant may choose a different mix of the same original recording; changing audio cancels that participant's readiness and requires Ready again.

## Rights and attribution

**Recordings and scores are not supplied.** Obtain your own materials lawfully, paying applicable charges. Buying a recording or score does not grant permission to redistribute its original, separated instrumental or `.magic` bundle.

Original project code/docs: GPL-3.0-only. Models and dependencies retain their own licenses. PDF note/symbol recognition uses Audiveris; the PDF-only measure/BPM mode does not run it. GP parsing uses PyGuitarPro; engraving uses Verovio; mobile rate/pitch processing uses Signalsmith Stretch. See [third-party notices and model provenance](THIRD_PARTY_NOTICES.md). Screenshots contain only project-authored synthetic music.

Automated checks distinguish desktop installation, browser execution, and real hardware validation; see [developer documentation](CONTRIBUTING.md). No claim of universally best separation, perfect recognition, or testing on every physical device is made.

To report a bug or suggest an improvement, use the contact link in the desktop, web or landing page footer. [jeongwoo.gobroad@gmail.com](mailto:jeongwoo.gobroad@gmail.com)


## Score annotations · 3.2.0

Choose Move, Pen, Pixel eraser or Stroke eraser above the score. Pick one of seven colors or an additional palette color and set the width. Pixel erasing removes only the ink beneath the brush; stroke erasing removes the touched pen stroke. Undo/redo are available. The original score is never altered. Ink belongs to its printed page and GP part and scales with zoom.

Selecting an editing tool disables automatic following. Choose Move for scrolling, then enable following again when ready. Desktop keeps a local draft; export .magic to carry it to another device. Imported .magic files can also be saved as annotated copies, preserving audio and pages without re-encoding and including any saved desktop timing changes. On the web, use the annotated .magic save button and complete the browser download before closing or reloading. Web drafts are kept only in the open document. Annotated archives need player 3.2.0 or later; legacy unannotated files still open. Session does not broadcast edits live: save and open the annotated copy before explicitly sharing it.

Markup starts in View mode with the toolbar collapsed. Edit/Done controls the tools; Hide/View controls the ink without deleting data. A stroke is one pointer press-to-release gesture; stroke erasing removes that entire gesture.

### Drawing with a stylus

The desktop app and web player give the pen priority when you draw or erase. A finger stroke appears immediately and remains provisional for 100 ms after you lift your finger. If a pen arrives during the stroke or during that interval, the app discards the touch edit. The app also ignores new touches for about 400 ms after you lift the pen or the device last detects it hovering. Lift and retouch the screen to resume finger drawing.

The player ignores multiple simultaneous touches. If the device reports contact size, the player also ignores touches measuring at least 64 screen pixels across their shorter axis. On devices that detect the eraser end of a pen, flipping the pen lets you use the pixel eraser temporarily without changing the selected tool.

If your palm still leaves marks, enable **펜 전용** (Pen only) in **필기 수정** (Edit annotations). You can still use a mouse. Select **이동** (Move) to scroll. The desktop app and each browser remember this setting separately. If the device reports your stylus as a finger, leave Pen only off. When a driver reports both pen and touch as mouse input, the player cannot tell them apart.
