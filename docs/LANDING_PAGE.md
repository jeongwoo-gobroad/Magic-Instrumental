# Landing page and GitHub Pages publication

## Follow-up

Keep the hero link to #follow-up, solo activation steps, headphone advice, note versus pitch-only behavior, local processing and Session limits. Preserve the separate install and upgrade routes. Verify 320, 390, 820 and 1280 px widths in both themes.

## 5.0.0 version and downloads

For 3.6.1 and earlier, place the standalone updater link before ordinary update
instructions. The previous path policy rejects Python subpackages. Keep the app
folder and external environment in place. For older straight-through archives,
point to a fresh analysis of the original PDF/GP, then a new export.

The landing version and immutable download URLs use 5.0.0. Follow the operating system appearance on the guide. Explain the system preference in the app and player, and keep both upgrade routes visible near the download. 3.6.2 and later can use the ordinary update action.

Lead with the redesigned PC app. Generate `docs/images/desktop-light.png` and `desktop-dark.png`
with `tools/capture_v2_screenshots.py` using the project-authored Practice Study.
The hero uses a `picture` element to match the visitor's light or dark setting.
The Pages publisher verifies both captures against the release tag before serving them
as `./web-hero.png` and `./web-hero-dark.png`. The social sharing image uses the absolute
Pages URL for the light screenshot. Run `tools/capture_header_screenshots.py` for separate
web player captures and desktop and phone landing previews in ignored `output/playwright/`.

For an existing `.magic`, open the file on the desktop and select `고정 BPM` next to
`시간표 · 보정`. Set the original BPM and first beat. Check the common meter for older
files. Select `저장`, then `.magic 복사본 저장` to take the revised timing to another
device. The web player plays back the saved timing. Only the desktop can change it.
Keep these steps separate from analysis of the original score.

The page explains the desktop timing choices for original PDF and GP files under
`악보 사전 분석 → 마디 진행`. Use `고정 BPM` for a known quarter-note tempo. With
`전체 길이 맞춤`, the app derives an average tempo from the performed beat count
and the time from the first score beat to the end of the audio, including any trailing silence.
Changing timing modes retains the signed start correction. Point users to
`시간표 · 보정 → 세부 설정 · 초 단위` for adjustments. Web playback uses the prepared
timeline and images. Save a new `.magic` on the desktop to carry over the updated timing
or to replace older GP pages with garbled dashes beside the page number.

The page also describes the mini metronome, BPM settings, options, palette and gear icons,
floating playback and 50% zoom. It distinguishes desktop timeline editing from web playback
and annotation.

The [public guide](https://jeongwoo-gobroad.github.io/Magic-Instrumental-Web/) is maintained separately from [Magic Player](https://jeongwoo-gobroad.github.io/Magic-Instrumental/).

- `index.html`: standalone HTML/CSS; no account, upload, runtime JavaScript or application backend dependency.
- `LICENSE`: GPL-3.0-only for original page code.
- The visible Session link opens the existing GitHub Pages player.
- The footer links to jeongwoo.gobroad@gmail.com for bug reports and suggestions, the author’s CV and the third-party notices.

Edit `landing/index.html` on `Magic-Instrumental/main` and publish through [Magic-Instrumental-Web](https://github.com/jeongwoo-gobroad/Magic-Instrumental-Web#readme). Its `sync.py` checks the released assets and image, then stages the HTML and PNG for Pages. Only `main:/docs` in that repository goes live. The former `landing-page` branch is retained for history. See the [deployment guide](https://github.com/jeongwoo-gobroad/Magic-Instrumental/blob/main/docs/DEPLOYMENT_BRANCHES.md).

Prepare versioned links with the release changes, but publish the page only after both immutable release ZIP assets exist and their downloaded bytes match the release checksums. Verify desktop/phone layout, download response, footer links and supported-format wording. Place desktop installation first, followed by home-screen installation and web updates, score requirements, instrument choices, first-song practice, Session and the remaining material. Recommend Guitar Pro sources (GP3/4/5) and explain how preparing audio isolates a selected instrument or creates a backing track without it.

For v3.0.7, use `Magic-Instrumental-3.0.7.zip` for a new installation and the normal `Magic-Instrumental-Updater.zip` for an existing installation, both under the immutable `v3.0.7` release URL. Publish these links only after the release assets have been downloaded and verified. Existing 2.4.x and 3.0.x installations can use the ordinary updater. Preserve all older tags and assets. Both desktop and web retain continuous centered PDF/GP following.

## Instrument choices and portable files in v3.0.7

Lead with one original mix plus several chosen separated versions in one `.magic`. Normal desktop saving always includes the original; users do not need a separate portable file for every instrument. The dialog is `한 곡을 .magic 파일 하나로 저장`, with `원곡 · 항상 포함`, `함께 담을 분리 음원`, `처음 재생할 음원`, `음질` and `원곡 1개 + 분리 음원 N개 · .magic 파일 하나`. Prepared separated entries start checked, and select-all/clear-selection affect only those entries. Clearing them all produces an original-only file. The initial audio can be the original or any checked version. Preserve the normal destination selection and overwrite confirmation. The original is a playable copy encoded with the same key, quality and shared gain as the other entries; do not imply a byte-for-byte source backup.

Explain source identity in beginner language: renamed or moved files with identical contents reuse the same song's results; edited or re-encoded files are separate. In developer terms the grouping key is the entire original file SHA-256. Existing preparation collects valid caches across jobs; the explicit `저장된 음원 불러오기` refresh can expose old results. Do not claim a new model run, implicit cache migration, new export-time cache-refresh action or direct merging of existing `.magic` archives. The portable formats and pipeline signatures remain unchanged.

The web groups only stored versions under `원곡`, `악기 없는 반주` and `악기만 듣기`, and offers `원곡 선택` (disabled as `원곡 선택됨` when active). With an original, the summary reads `원곡 + 분리 음원 N개 · 한 파일에 함께 담겨 있습니다.`. Switching uses the same pause and explicit Play/Session Ready behavior as any other audio choice. An old file without an original remains playable and shows re-export guidance in `다른 음원을 추가하려면`; updating the app cannot add missing audio to that file. Parenthesized combined labels such as `(보컬 + 기타) 없는 반주` make all removed targets clear, including when displaying older files whose stored labels omitted the parentheses.

Describe vocals, guitar, drums, bass and keyboard isolation and removal using the shipped `준비할 음원` checkbox grid, `전체 선택`, `선택 해제` and `체크한 음원 준비` controls. Checking two or more `없는 반주` choices prepares the individual results plus one combination of all checked removal targets, selected initially. For example, checking vocal and guitar removal also prepares `(보컬 + 기타) 없는 반주`. `만 듣기` choices remain individual. Combined audio is prepared from successive residuals on the computer, never by adding or subtracting overlapping complete listening versions in the browser. `저장된 음원 불러오기` verifies existing current-format cache entries, including completed combinations, without inference. The top playback selector lists only actual available cached or included archive choices, separately from the preparation checkboxes. A model can cache additional parts during one run; those actual files may appear despite their unchecked preparation boxes. A single stored audio remains visible with selection disabled; multiple stored entries remain selectable even if not decoded yet. Web places the stored count beside the selector and folds PC preparation/re-export steps into `다른 음원을 추가하려면`. Missing choices must be prepared on PC and, for the web, included in a new `.magic` export. Keyboard (`keys`), piano and synthesizer remain distinct choices. Keep model parameters and benchmark comparisons in the linked separation-model document.

The desktop `상세 옵션` button sits directly below `처리 내역 보기`. Its separate dialog has editable `음원 캐시 폴더` and `악보 분석 캐시 폴더` fields with `폴더 선택…`, copy and open-folder actions. Use a short expandable landing explanation: open details, choose/type the folders, and press `저장`. Explain that saved locations persist and apply to subsequent preparation/discovery/analysis, while current files remain usable and old files are not moved or deleted. `기본 위치로` only resets the draft until saved. Actual current file paths appear under `현재 곡에 사용 중인 파일 보기`; full path and imported `.magic` storage details belong in the user guide. Keep the distinction between a configurable storage folder and the actual current file clear.

Both desktop and web provide `옵션 숨기기` and `옵션 펼치기`. Desktop Play is a prominent button at the left of the transport row, outside the scrollable/collapsible options panel. Explain that playback and audio selection remain reachable while the left sidebar scrolls. With options hidden, the outer page scrollbar moves the transport and score tools together. Preserve the user's score position and per-app preference. This viewing change requires no new audio processing or `.magic` export. The static web player uses audio prepared on the computer; do not imply browser-side model execution.

One `.magic` contains the original plus selected prepared choices from the base options and actual combined-removal tracks. The base options are the original recording and isolated/without-target versions for vocals, guitar, drums, bass, keyboard, piano and synthesizer. Users choose which ready separated versions to include and which audio opens first. Tell users to check the combined name, such as `(보컬 + 기타) 없는 반주`, in `함께 담을 분리 음원` when they want to carry that combination. PC and web select the saved version separately from the score part; changing audio pauses at the same original-media position and preserves practice settings. Session participants must press Ready again after changing audio. Do not suggest that a browser generates missing audio versions.

The desktop `.magic 연습 파일 열기` control opens included audio, score pages and timing without rerunning separation or score analysis. Verified results are cached by the actual archive content. Ordinary separation caches remain tied to original audio and processing settings. Formats 1–4 continue to open. New exports with only explicitly selected base audio options retain format 4 and require player 3.0.0 or later; files containing a combination use format 5 and require desktop/web player 3.0.2 or later. Keep format numbers and detailed limits in `MAGIC_FORMAT.md`; the landing page needs only the corresponding player-version guidance.

A file containing only independent removal tracks does not gain a combined track when the player is updated. To add one, users return to the original project, check the needed removal choices together, prepare them and save a new `.magic` including the combined entry. They can reuse the existing reviewed score timing without reanalyzing the score. Existing files need no changes for ordinary playback. Link to detailed instructions for imported-project editing limits.

Explain the iPad file-opening sequence in the first-song section: open the player in Safari or Chrome, or launch the installed home-screen app, then use `.magic 파일 열기`. Wait for the song title, duration and score before pressing Play. Retain the v2.4.6 separation between loading and audio activation. Version 2.4.7 additionally requests music-playback audio-session behavior where supported, from an explicit Play, metronome or Session Ready action. Playing existing bundles needs no rename or new export. If sound preparation fails, users can retry Play or Session Ready without reopening the file, preserving the selected part, position and practice settings. Returning from another app alone does not resume playback. Existing cached pages follow the migration and update steps below, with 3.0.7 or later shown in the footer. Keep physical iPad selection and speaker-output claims separate from desktop Chromium/WebKit automation. Do not claim that an internal audio graph proves sound at the device speaker.

The earlier v2.4.5 release added accompaniment quality to `.magic` export. The current desktop `한 곡을 .magic 파일 하나로 저장` dialog's `음질` defaults to `MP3 256 kbps · 권장`; it also offers 128, 192 and 320 kbps MP3 and `WAV · 무손실`, then `저장 위치 선택…`. Keep the landing explanation short. Existing WAV bundles keep working and are not converted automatically; both MP3 and WAV bundles follow the base-option/combination player-version requirements above. Earlier different deployments also displayed 2.4.5; current user guidance points to 3.0.7 or later through the web update instructions. Describe smaller embedded audio files, with total savings depending on selected audio and score assets. Do not promise a fixed reduction ratio or lower playback memory: the player decodes the active audio before playback. Keep codec/schema details in `MAGIC_FORMAT.md`.

## Web app installation and updates

Keep the existing `#tablet-install` anchor. Include desktop Chrome on Windows and Mac, Windows Edge and Safari’s Add to Dock on macOS Sonoma 14 or later. Cover both iPhone and iPad in the mobile Apple instructions. Launch the installed icon online to prepare the cache and keep local copies of practice files. The [player guide](https://github.com/jeongwoo-gobroad/Magic-Instrumental/blob/main/web_player/README.md) includes the platform-specific links.

Link to the player URL first and tell users to add that player page. Give separate paths for iPad Safari, iPad Chrome and Android Chrome, retaining the direct browser option. Safari uses Share → Add to Home Screen → Add; opening More may be needed, and Open as Web App should be enabled when offered. Chrome on iPad also supports Share → Add to Home Screen → Add; if unavailable, offer the same player URL in Safari. Android Chrome uses More → Install and create shortcuts → Install, with older Install app / Add to Home screen labels noted. Source links: [Apple iPad guide](https://support.apple.com/ko-kr/guide/ipad/ipad8f1f7a29/ipados), [Google iPad Chrome guide](https://support.google.com/chrome/answer/9658361?hl=ko&co=GENIE.Platform%3DiOS) and [Google Android Chrome guide](https://support.google.com/chrome/answer/9658361?hl=ko&co=GENIE.Platform%3DAndroid). Do not promise identical menus on every OS/browser version.

Explain the first online launch and `오프라인 준비 완료`; offline solo practice is supported, while Session needs internet. v2.4.8 checks for web updates on launch, foreground return, reconnection and `업데이트 확인`. Only a downloaded, verified build offered by the active worker can expose `업데이트 적용 · 다시 열기`; do not describe a failed/offline check as proof of the latest version. Never reload the open page automatically. Applying a prepared update works offline but requires selecting the local `.magic` again. Tell users to finish file loading/audio preparation, stop playback, turn off the metronome, and leave Session before applying. Apply is blocked during those activities and Session connection/membership; receiving an update must not interrupt practice.

Keep the initial migration distinct: v2.4.7 and older pages lack the new buttons. Open the existing home-screen app itself online to receive the assets, then refresh or fully close/reopen it and check for 3.0.7 or later. Browser-tab users do the same in their existing tab. Do not require deleting/reinstalling the home-screen app or regenerating existing bundles merely to update the player. The landing stays a static introduction page; all installation steps target the existing player.

## Score and following descriptions

For v2.4.2, distinguish notation data from PDF display and geometry. A corresponding selected MusicXML file, or a valid MusicXML attachment embedded in the PDF, is preferred for notation analysis. Without it, PDF note recognition can be supplemented by supported printed navigation text and music-font glyphs. An arbitrary XML attachment is not necessarily MusicXML. Do not promise universal recognition of a publisher's scores, every font, or a scan.

With a PDF and either tempo option, users can select `PDF 마디선·반복 기호와 입력 박자 사용` to skip MusicXML and optical music recognition. This uses printed barlines, supported repeat and navigation signs, and the entered meter. To override a missed or ambiguous jump, specify the performed order in `연주 순서 직접 보정`. The separate automatic mode can still fall back to geometry and fixed BPM if recognition fails. It can find measure layouts in paired standard-notation/TAB PDFs and multi-staff scores; this does not split parts or transcribe TAB numerals into pitches. Invalid or conflicting navigation and a failed supplied MusicXML analysis must not be described as successful straight-through playback. Explain that users need to check repeat/coda routes, pickups, meter/tempo changes and the actual recording before relying on following. PNG/JPG/JPEG are not direct inputs, and image-based PDFs may fail recognition.

Use the current UI labels for the PDF MusicXML selector and all three timing choices. v2.4.9 stacks PDF and GP pages vertically and centers the active measure in the score viewport, with space above and below the document so first/last measures can also center. Consecutive forward system/page transitions within one viewport height move smoothly; longer moves, seeks, repeats and coda jumps go directly to the intended location. Simultaneous staves are centered as one block, so tall full scores still need an appropriate user-selected zoom or page fit. Do not guarantee that the next page is always visible: preview depends on zoom, viewport height and the original page margins. Suggest lower zoom, desktop page fit or more vertical space when needed; preserve complete source pages. Manual movement suspends following; re-enabling `자동 넘김 · 스크롤` on desktop or `자동 따라가기` on web immediately centers the actual current measure, including when paused. Saved measure boxes adapt to zoom, resize and preparation-panel changes without reanalysis. Only missing legacy measure positions require `악보 사전 분석` → `기존 마디 시간표 유지 · 화면 이동 경로만 분석`; this preserves the existing timeline. Corrected timings require a new `.magic` export, but the centered-view change alone does not.

For v2.4.4, describe `마디 강조` as an optional display setting, on by default on both desktop and web. Each app/browser remembers its own choice. Turning it off hides only the colored measure overlay; following, measure numbers, playback and timing remain independent. Turning it back on uses the existing measure positions. Keep the landing explanation brief and leave the detailed controls in the user guides.

## Deployment verification

After publishing, verify the GitHub Pages deployment with `sync.py --live` from the publisher checkout. Use direct Pages links. Confirm the pen-only guidance, the switch to ChatGPT Sites and the adaptive 3–10 second reservation. Never test the retired host. Keep Session links, author/CV attribution, third-party notice and existing design intact.

Roll back the guide via the publisher repository. Guide updates need no server login, relay restart or DNS/TLS change. Keep private addresses, operational backups and credentials outside both public repositories.

3.0.7: Introduce separate light/dark foreground and background selection, desktop preview/save and web immediate persistence, and current-mode reset. Keep score colors unchanged.

## Editing guidance

Keep the screenshot public allowlist and image URLs in sync. Landing copy
states that measure/timing detail editing is desktop-only while annotations remain available on both.
