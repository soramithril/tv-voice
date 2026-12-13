# tv-voice

Records the 7 AM good-morning for the TV in Jake's room ("Jake's TV", the `home-tv` app) before dawn, so no PC has to
be on. The voices are Jake's friend's, cloned with [OmniVoice](https://github.com/k2-fsa/OmniVoice), and shuffled every day.

## What happens each morning

1. **3:23 AM** (Toronto, winter; 4:23 in summer) the `morning` workflow starts. A second try at 4:43 stops straight away
   if the first one already made today's recording. GitHub sometimes starts scheduled jobs late, hence two.
2. `make_morning.py` writes the script the same way the TV does (`home-tv/assets/web/home.js`, `briefingText`):
   good morning and the date, the weather around 7 AM, the day's plans (if the Notion/calendar secrets exist),
   the coach's training report (see below), the Stoic thought of the day (`quotes.json`, the same list and order as the TV's `quotes.js`, so it matches the home
   screen), then the hand-off to Good Mythical Morning.
3. It casts the show (`voices.json`), like a little morning podcast about Jake's day:
   - **Hosts**: Tommy and the wizard chat back and forth. They take turns leading: the lead says good morning, the other
     gives the weather, the lead reacts (rain, snow, cold, a nice day) and asks what's on, the other runs through the plans.
   - **Coach**: when the Fitness log has something to say, the host hands to the coach for the training report, and
     the other host brings in the quote afterwards.
   - **Quote**: the stoic voice, the robot or the coach reads the Stoic quote, rotating so each gets a turn and none
     twice in a row.
   - **Hand-off**: whichever host didn't speak just before the quote says "Here's Good Mythical Morning".
   Every line comes in a few versions, picked fresh each day. Edit `voices.json` to change any of it.
4. OmniVoice speaks each line on the runner's CPU (about 25–40 minutes in all). Every line is brought to the same
   loudness, the whole show to about YouTube's loudness (−14 LUFS, peaks limited), then it's one MP3, locked with the TV's
   public key (`tv.pub`): only the TV can open it.
5. `briefing.bin` (the locked MP3) and `briefing.json` (just the date and who spoke) go to the **today** release.
   The TV downloads them at 6:40 AM, and again at 7:00 if it missed them; a newer one made the same day replaces the
   older one. No recording for today → the TV uses its own voice.

Nothing said in the recording, and none of the voice clips, is ever in this repo or its logs.

## Which morning a recording is for, and the hosts' sayings (Dec 12)

- GitHub was starting the 3:23 AM job about 17 hours late, around 8 PM the evening before, so every recording carried
  the wrong date and the TV fell back to its own voice (Dec 5 to 12). `make_morning.py` now makes a run from noon
  onward for **tomorrow** morning (date, weather, plans), and a run before noon for today.
- After each thing a host says he adds a saying of his own (`asides` in `voices.json`): the wizard's dry and wise,
  Tommy's in rhyme, none repeated within a day. That roughly doubles the hosts' lines, so recording takes longer
  (the job allows 2 hours).

## The coach's training report

Read from two tables on the **Fitness** page in Notion (Command Center > Fitness), with the same `NOTION_KEY`:

- **Fitness log**: one row per weigh-in, lift, run, walk or day of steps (`Date`, `Type`, `Weight lb`, `Distance km`,
  `Minutes`, `Steps`). Claude adds the rows: what Jake says on a call, his Strava runs and walks, his step count.
- **Fitness targets**: rows named `Protein`, `Steps`, `Goal weight` (a `Value` each) and `Cut ends` (a `Date`, counted
  down to). A row named `Coach note` with today's `Date` adds its `Notes` as the coach's last line, for advice such as
  an easy day.

The coach says only what the log has: yesterday's run or walk and the streak, yesterday's steps, days since the last
lift, the last weigh-in and how it moved, the protein target and the days left in the cut. An empty or unreadable log
means no coach that morning. To check that the integration can see the tables, change `.github/check` and push: the
`check` workflow answers in a few seconds and prints only whether it could read them, never what they hold. To drop the
report, take `fitness_voice` out of `voices.json`.

## Secrets (Settings → Secrets and variables → Actions)

| Secret | What it is |
|---|---|
| `VOICE_WIZARD`, `VOICE_COACH`, `VOICE_STOIC`, `VOICE_TOMMY`, `VOICE_ROBOT` | One 7–10 second clip of each voice and what it says (`tools/pack_voice.py` makes the value). Required. |
| `NOTION_KEY` | Optional. The Notion integration secret the TV uses, so the recording can mention personal tasks (Tasks & Ideas, Project = Personal) and the coach can read the Fitness page. The integration needs access to both in Notion. |
| `ICAL_URL` | Optional. The calendar's private iCal link, the same one the TV uses. |

## Adding or changing a voice

1. Cut a clean 3–10 second clip of the new voice (no music, one speaker, whole sentences).
2. `python tools/pack_voice.py clip.wav "Exactly what the clip says." > clip.secret`
3. Paste it as a new `VOICE_<NAME>` secret, delete `clip.secret`, add the voice to `voices.json` and its secret to the
   `env:` list in `.github/workflows/morning.yml`.

## Testing

- **Run workflow** on the Actions tab (pick a host or quote voice to hear a particular one), or change `.github/run` and push.
  Either way it publishes for the TV straight away.
- Locally: `DATE=2026-12-25 HOST=wizard QUOTE_VOICE=robot PLAIN=1 SHOW_SCRIPT=1 python make_morning.py` (needs the `VOICE_*`
  values in your environment) also writes `out/plain.mp3` to listen to and prints the script. `PLANS_TEXT="..."` tries out the
  plans part without Notion, and `FITNESS_TEXT="..."` the coach's part. Never set `SHOW_SCRIPT` in the workflow: its logs are public.
- On the TV: `adb shell am start -n ca.white.hometv/.MainActivity --ez fetch_brief true`, then `--ez play_brief true`.

## Notes

- OmniVoice's code is Apache 2.0, but its trained model is licensed for **non-commercial use only** (CC-BY-NC):
  fine for a personal TV, not for anything for the business.
- Only clone voices whose owner said yes. These are Jake's friend's, with his OK.
- GitHub switches off schedules in public repos after 60 days without commits, so the workflow commits `.github/alive`
  every few weeks.
