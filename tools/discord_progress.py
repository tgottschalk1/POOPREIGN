"""Send meaningful mission milestones; credentials only in env or .local/discord.json.

Missing credentials queue the message locally. Run --flush after configuring them.
"""
import argparse
import json
import os
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / 'logs/discord_pending.json'


def webhook():
    value = os.environ.get('DISCORD_WEBHOOK_URL', '')
    config = ROOT / '.local/discord.json'
    if not value and config.exists():
        value = json.loads(config.read_text()).get('webhook_url', '')
    if value:
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme != 'https' or parsed.hostname not in ('discord.com', 'discordapp.com') or not parsed.path.startswith('/api/webhooks/'):
            raise ValueError('Invalid Discord webhook configuration (value withheld)')
    return value


def send(message, url):
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query)
    query['wait'] = ['true']
    endpoint = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query, doseq=True)))
    payload = json.dumps({'content': message, 'allowed_mentions': {'parse': []}}).encode()
    request = urllib.request.Request(endpoint, payload, {'Content-Type': 'application/json', 'User-Agent': 'BossLab-Mission/1.0'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'Discord HTTP {error.code}; message remains queued') from None
    except Exception:
        # Exception strings may contain the credential-bearing request URL.
        raise RuntimeError('Discord connection failed; message remains queued') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('message', nargs='?')
    parser.add_argument('--flush', action='store_true')
    args = parser.parse_args()
    if not args.flush and not args.message:
        parser.error('Supply a milestone message or --flush')
    pending = json.loads(QUEUE.read_text()) if QUEUE.exists() else []
    if args.message:
        if len(args.message) > 2000:
            parser.error('Message exceeds Discord content limit')
        if args.message not in pending:
            pending.append(args.message)
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps(pending, indent=2))
    url = webhook()
    if not url:
        print(f'Discord not configured; {len(pending)} milestone(s) queued locally')
        return
    while pending:
        send(pending[0], url)
        pending.pop(0)
        QUEUE.write_text(json.dumps(pending, indent=2))
    print('Discord milestones delivered')


if __name__ == '__main__':
    main()
