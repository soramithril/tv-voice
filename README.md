# tv-voice

Records the 7 AM good-morning for the TV in Jake's room ("Jake's TV", the `home-tv` app) before dawn, so no PC has to
be on. The voices are Jake's friend's, cloned with [OmniVoice](https://github.com/k2-fsa/OmniVoice), and shuffled every day.

## What happens each morning

1. **4:23 AM** (Toronto, winter; 5:23 in summer) the `morning` workflow starts. A second try at 5:13 stops straight away
   if the first one already made today's recording. GitHub sometimes starts scheduled jobs late, hence two.
2. `make_morning.py` writes the script the same way the TV does (`home-tv/assets/web/home.js`, `briefingText`):
   good morning and the date, the weather around 7 AM, the day's plans (if the Notion/calendar secrets exist),
   the Stoic thought of the day (`quotes.json`, the same list and order as the TV's `quotes.js`, so it matches the home
   screen), then the hand-off to Good Mythical Morning.
3. It picks the cast (`voices.json`):
   - **Host**: a different voice every day, shuffled so each voice gets one turn every five days and none twice in a row.
   - **Quote**: a second voice reads the Stoic quote (`quote_weight` sets who's picked most).
   - **Hand-off**: usually the host; about one day in three a third voice says "Here's Good Mythical Morning".
4. OmniVoice speaks each part on the runner's CPU (about 10–15 minutes), the parts are joined into one MP3,
   and it's locked with the TV's public key (`tv.pub`): only the TV can open it.
5. `briefing.bin` (the locked MP3) and `briefing.json` (just the date and who spoke) go to the **today** release.
   The TV downloads them at 6:40 AM, and again at 7:00 if it missed them. No recording for today → the TV uses its own voice.

Nothing said in the recording, and none of the voice clips, is ever in this repo or its logs.

## Secrets (Settings → Secrets and variables → Actions)

| Secret | What it is |
|---|---|
| `VOICE_WIZARD`, `VOICE_COACH`, `VOICE_STOIC`, `VOICE_TOMMY`, `VOICE_ROBOT` | One 7–10 second clip of each voice and what it says (`tools/pack_voice.py` makes the value). Required. |
| `NOTION_KEY` | Optional. The Notion integration secret the TV uses, so the recording can mention personal tasks (Tasks & Ideas, Project = Personal). |
| `ICAL_URL` | Optional. The calendar's private iCal link, the same one the TV uses. |

## Adding or changing a voice

1. Cut a clean 3–10 second clip of the new voice (no music, one speaker, whole sentences).
2. `python tools/pack_voice.py clip.wav "Exactly what the clip says." > clip.secret`
3. Paste it as a new `VOICE_<NAME>` secret, delete `clip.secret`, add the voice to `voices.json` and its secret to the
   `env:` list in `.github/workflows/morning.yml`.

## Testing

- **Run workflow** on the Actions tab (pick a host or quote voice to hear a particular one), or change `.github/run` and push.
  Either way it publishes for the TV straight away.
- Locally: `DATE=2026-12-25 HOST=wizard PLAIN=1 python make_morning.py` (needs the `VOICE_*` values in your environment) also
  writes `out/plain.mp3` to listen to.
- On the TV: `adb shell am start -n ca.white.hometv/.MainActivity --ez fetch_brief true`, then `--ez play_brief true`.

## Notes

- OmniVoice's code is Apache 2.0, but its trained model is licensed for **non-commercial use only** (CC-BY-NC):
  fine for a personal TV, not for anything for the business.
- Only clone voices whose owner said yes. These are Jake's friend's, with his OK.
- GitHub switches off schedules in public repos after 60 days without commits, so the workflow commits `.github/alive`
  every few weeks.
