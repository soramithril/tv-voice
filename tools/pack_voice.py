#!/usr/bin/env python3
"""Turns a clean 3-10 second voice clip into the value for a VOICE_<NAME> secret.

    python tools/pack_voice.py clip.wav "Exactly what the clip says." > wizard.secret

The value is JSON: the clip as Ogg/Opus (base64) plus its words. GitHub secrets hold up to 48 KB, so the clip is squeezed
just enough to fit (speech at 20-32 kbps still sounds clean). Needs ffmpeg with libopus.
Keep the .secret file off GitHub: paste it into Settings > Secrets and variables > Actions, then delete it.
"""
import base64, json, subprocess, sys, tempfile, os

def pack(wav, text, limit=46000):
    for kbps in (32, 28, 24, 20, 16):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'v.ogg')
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', wav, '-ac', '1', '-ar', '24000', '-c:a', 'libopus',
                            '-b:a', '%dk' % kbps, '-application', 'voip', f], check=True)
            v = json.dumps({'text': text, 'ogg': base64.b64encode(open(f, 'rb').read()).decode()})
        if len(v) <= limit: return v, kbps
    sys.exit('clip too long: keep it under about 10 seconds')

if __name__ == '__main__':
    v, kbps = pack(sys.argv[1], sys.argv[2])
    sys.stderr.write('%d characters (%d kbps)\n' % (len(v), kbps))
    print(v)
