#!/usr/bin/env bash
# Live Minutes - install the plugin on a BigBlueButton 3.0 / 4.0 server.
#
#   sudo bash install-bbb.sh [--backend http://127.0.0.1:8125] [--key KEY] [--bbb 30|40]
#   sudo bash install-bbb.sh --remove
#
# What it does (every step prints what it found; backups go to /root/live-minutes-backup-<time>/):
#   1. picks the plugin build for this BigBlueButton version (dist/bbb30 or dist/bbb40)
#   2. copies it to /var/www/bigbluebutton-default/assets/plugins/LiveMinutes/
#   3. registers it for every new meeting (merged into pluginManifests in bbb-web.properties)
#   4. installs the nginx snippet: /bigbluebutton/live-minutes/ -> the Live Minutes server,
#      reachable only with a valid BigBlueButton session (rolled back if nginx -t fails)
#   5. checks end to end: a stranger gets 401, a participant of a throwaway meeting gets 101
#
# The proxy key: pass --key, or set LM_PROXY_KEY, or a new one is generated and kept in
# /etc/bigbluebutton/live-minutes.key. Put the same value in the server's .env (LM_PROXY_KEY).
set -euo pipefail

NAME=LiveMinutes
DEST=/var/www/bigbluebutton-default/assets/plugins/$NAME
NGX=/etc/bigbluebutton/nginx/live-minutes.nginx
PROPS=/etc/bigbluebutton/bbb-web.properties
KEYFILE=/etc/bigbluebutton/live-minutes.key
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=/root/live-minutes-backup-$STAMP

BACKEND=http://127.0.0.1:8125
KEY=${LM_PROXY_KEY:-}
BBB=""
REMOVE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --backend) BACKEND=${2:?}; shift 2 ;;
    --key) KEY=${2:?}; shift 2 ;;
    --bbb) BBB=${2:?}; shift 2 ;;
    --remove) REMOVE=1; shift ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "STOP: unknown option $1 (see --help)"; exit 1 ;;
  esac
done

[ "$(id -u)" = 0 ] || { echo "STOP: run with sudo"; exit 1; }
command -v python3 >/dev/null || { echo "STOP: python3 is required"; exit 1; }
[ -d /etc/bigbluebutton ] || { echo "STOP: /etc/bigbluebutton not found - is this a BigBlueButton server?"; exit 1; }
BBB_HOST=$(bbb-conf --secret 2>/dev/null | awk '/URL:/{print $2}' | sed -E 's#^https?://##; s#/.*$##')
SECRET=$(bbb-conf --secret 2>/dev/null | awk '/Secret:/{print $2}')
[ -n "$BBB_HOST" ] && [ -n "$SECRET" ] || { echo "STOP: bbb-conf --secret did not report URL and Secret"; exit 1; }
MURL="https://$BBB_HOST/plugins/$NAME/manifest.json"

backup() {   # backup <file-or-dir>
  [ -e "$1" ] || return 0
  mkdir -p "$BACKUP"; cp -a "$1" "$BACKUP/"
}

manifests() {   # manifests add|remove  -> prints yes when the file changed
  python3 - "$PROPS" "$MURL" "$1" <<'PY'
import json, re, sys
path, url, op = sys.argv[1:4]
try:
    s = open(path, encoding="utf-8").read()
except FileNotFoundError:
    s = ""
m = re.search(r"^pluginManifests=(.*)$", s, re.M)
lst = json.loads(m.group(1)) if m and m.group(1).strip() else []
has = any(isinstance(x, dict) and x.get("url") == url for x in lst)
if op == "add" and has or op == "remove" and not has:
    print("no"); sys.exit()
lst = lst + [{"url": url}] if op == "add" else [x for x in lst if not (isinstance(x, dict) and x.get("url") == url)]
line = "pluginManifests=" + json.dumps(lst, separators=(",", ":"))
if m:
    s = s.replace(m.group(0), line)
else:
    s = s.rstrip("\n") + ("\n" if s else "") + line + "\n"
open(path, "w", encoding="utf-8").write(s)
print("yes")
PY
}

if [ "$REMOVE" = 1 ]; then
  backup "$PROPS"; backup "$NGX"; backup "$DEST"
  [ "$(manifests remove)" = yes ] && echo "   unregistered from pluginManifests"
  rm -rf "$DEST" "$NGX"
  nginx -t >/dev/null 2>&1 && systemctl reload nginx
  systemctl restart bbb-web
  echo "removed (backups in $BACKUP). The key file $KEYFILE was kept."
  exit 0
fi

echo "== 1. BigBlueButton version"
if [ -z "$BBB" ]; then
  VER=$(dpkg-query -W -f='${Version}' bbb-html5 2>/dev/null || true)
  MAJOR=$(printf %s "$VER" | sed -nE 's/^([0-9]+:)?([0-9]+)\..*/\2/p')
  case "$MAJOR" in
    3) BBB=30 ;;
    4) BBB=40 ;;
    *) echo "STOP: could not tell the BigBlueButton version from bbb-html5 '$VER' - pass --bbb 30 or --bbb 40"; exit 1 ;;
  esac
  echo "   bbb-html5 $VER -> build bbb$BBB"
fi
case "$BBB" in 30|40) ;; *) echo "STOP: --bbb must be 30 or 40"; exit 1 ;; esac
SRC=""
for d in "$HERE/../plugin/dist/bbb$BBB" "$HERE/dist/bbb$BBB" "$HERE/plugin/bbb$BBB"; do
  [ -f "$d/$NAME.js" ] && [ -f "$d/manifest.json" ] && { SRC=$(cd "$d" && pwd); break; }
done
[ -n "$SRC" ] || { echo "STOP: plugin build dist/bbb$BBB not found (run: cd plugin && npm ci && npm run build-bundle)"; exit 1; }
echo "   plugin files: $SRC"

echo "== 2. prerequisites"
printf %s "$BACKEND" | grep -qE '^https?://[A-Za-z0-9.:_-]+$|^https?://\[[0-9A-Fa-f:]+\](:[0-9]+)?$' \
  || { echo "STOP: --backend must be scheme://host:port with no path, e.g. http://127.0.0.1:8125"; exit 1; }
curl -s -m 5 -o /dev/null http://127.0.0.1:8090/ || { echo "STOP: bbb-web is not answering on 127.0.0.1:8090"; exit 1; }
echo "   bbb-web answers on 127.0.0.1:8090"
H=$(curl -s -m 5 "$BACKEND/health" || true)
if printf %s "$H" | grep -q '"ok"'; then echo "   Live Minutes server at $BACKEND: $H"
else echo "   WARNING: no healthy Live Minutes server at $BACKEND yet ($H) - the end-to-end check will fail until it runs"; fi

if [ -z "$KEY" ] && [ -s "$KEYFILE" ]; then KEY=$(cat "$KEYFILE"); echo "   using the key in $KEYFILE"; fi
if [ -z "$KEY" ]; then
  KEY=$(python3 -c "import secrets; print(secrets.token_hex(24))")
  echo "   generated a new proxy key"
fi
printf %s "$KEY" | grep -qE '^[A-Za-z0-9_-]{24,}$' || { echo "STOP: the proxy key must be 24+ characters of A-Z a-z 0-9 _ -"; exit 1; }
( umask 077; printf %s "$KEY" > "$KEYFILE" )

echo "== 3. plugin files -> $DEST"
backup "$DEST"
install -d -m 755 "$DEST"
find "$DEST" -maxdepth 1 -type f -delete
find "$SRC" -maxdepth 1 -type f -exec install -m 644 {} "$DEST/" \;
grep -o '"version": *"[^"]*"' "$DEST/manifest.json" | sed 's/^/   /'

echo "== 4. load the plugin in every new meeting ($PROPS)"
touch "$PROPS"; backup "$PROPS"
CHANGED=$(manifests add)
grep "^pluginManifests=" "$PROPS" | sed 's/^/   /'
if [ "$CHANGED" = yes ]; then systemctl restart bbb-web && echo "   bbb-web restarted (meetings started from now on load the plugin)"
else echo "   already registered"; fi

echo "== 5. nginx: /bigbluebutton/live-minutes/ -> $BACKEND"
grep -Rqs "/etc/bigbluebutton/nginx/\*.nginx" /etc/nginx/ || echo "   WARNING: the BigBlueButton nginx site does not include /etc/bigbluebutton/nginx/*.nginx"
backup "$NGX"
sed -e "s#__BACKEND__#$BACKEND#g" -e "s#__KEY__#$KEY#g" "$HERE/nginx/live-minutes.nginx.tpl" > "$NGX"
chmod 600 "$NGX"
if nginx -t 2>/tmp/live-minutes-nginx.txt; then
  systemctl reload nginx && echo "   nginx reloaded"
else
  echo "   nginx -t FAILED - restoring"; cat /tmp/live-minutes-nginx.txt
  if [ -f "$BACKUP/$(basename "$NGX")" ]; then cp "$BACKUP/$(basename "$NGX")" "$NGX"; else rm -f "$NGX"; fi
  nginx -t >/dev/null 2>&1 && systemctl reload nginx
  exit 1
fi

echo "== 6. checks through https://$BBB_HOST"
sleep 1
echo "   health: $(curl -s -m 8 "https://$BBB_HOST/bigbluebutton/live-minutes/health" || echo NO ANSWER)"
echo "   stranger (no session) gets: HTTP $(curl -s -m 8 -o /dev/null -w '%{http_code}' "https://$BBB_HOST/bigbluebutton/live-minutes/api/session?sessionToken=nobody000000")   (401 = correctly refused)"
python3 - "$SECRET" "$BBB_HOST" <<'PY'
import base64, hashlib, http.cookiejar, os, socket, ssl, sys, urllib.error, urllib.parse, urllib.request
sec, host = sys.argv[1], sys.argv[2]
base = f"https://{host}/bigbluebutton/api/"
def signed(call, params):
    q = urllib.parse.urlencode(params)
    return f"{base}{call}?{q}&checksum={hashlib.sha256((call + q + sec).encode()).hexdigest()}"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
mid = "live-minutes-install-check-" + os.urandom(4).hex()
try:
    op.open(signed("create", {"meetingID": mid, "name": "Live Minutes install check", "record": "false"}), timeout=15).read()
    loc = ""
    try:
        urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect).open(
            signed("join", {"meetingID": mid, "fullName": "Install check", "role": "VIEWER"}), timeout=15)
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
    tok = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query).get("sessionToken", [""])[0]
    if not tok:
        raise RuntimeError("join did not return a session token")
    cookie = "; ".join(f"{c.name}={c.value}" for c in jar)
    s = ssl.create_default_context().wrap_socket(socket.create_connection((host, 443), timeout=10), server_hostname=host)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET /bigbluebutton/live-minutes/ws?sessionToken={tok} HTTP/1.1\r\nHost: {host}\r\n"
               f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
               f"Sec-WebSocket-Version: 13\r\nOrigin: https://{host}\r\nCookie: {cookie}\r\n\r\n").encode())
    line = s.recv(200).decode(errors="replace").splitlines()[0]
    s.close()
    print(f"   participant of a throwaway meeting gets: {line}   (101 = end to end OK)")
    if " 101 " not in line + " ":
        print("   401: BigBlueButton refused the session; 403: the server refused the proxy key, peer or origin"
              " (compare LM_PROXY_KEY, auth.trusted_peers, auth.allowed_origins); 502: the server is not running")
except Exception as e:
    print(f"   end-to-end check could not run: {e}")
finally:
    try:
        op.open(signed("end", {"meetingID": mid}), timeout=15).read()
    except Exception:
        pass
PY
curl -s -m 8 -o /dev/null -w "   plugin bundle: HTTP %{http_code}\n" "https://$BBB_HOST/plugins/$NAME/$NAME.js"

echo
echo "Proxy key (put it in the Live Minutes server's .env as LM_PROXY_KEY, then restart it):"
echo "   $KEYFILE  (fingerprint $(printf %s "$KEY" | sha256sum | cut -c1-12))"
[ -d "$BACKUP" ] && echo "Backups: $BACKUP"
echo "Next: start a NEW meeting - the CC button and the Live Minutes panel appear in it."
