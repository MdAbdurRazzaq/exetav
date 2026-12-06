#!/usr/bin/env bash
# Bounded, checksum-gated download of one release archive (SIF-DEV-005 R11).
#
#   fetch_git_source.sh <destination-file> <sha256> <url> [<url> ...]
#
# The first hosted run failed here with `curl: (92) HTTP/2 stream 0 was not closed cleanly: PROTOCOL_ERROR` from one
# mirror, on the only attempt the job made. This script:
#
#  * uses HTTP/1.1 (--http1.1), which avoids the HTTP/2 stream error entirely; TLS 1.2 or newer; only the protocol in
#    $FETCH_PROTO (default "=https"), also for redirects; at most 3 redirects;
#  * tries each URL at most $FETCH_ATTEMPTS times (default 3), each attempt limited to $FETCH_MAX_TIME seconds
#    (default 90) of transfer, with a pause of attempt*$FETCH_SLEEP seconds (default 5) between attempts, and stops
#    starting new attempts after $FETCH_DEADLINE seconds (default 900) in total. Every network error, HTTP error or
#    truncated body is just a failed attempt; the next attempt or the next URL follows;
#  * writes to `<destination>.part`, computes the SHA-256 of that file and compares it with the pinned value. A match
#    renames the file to the destination. A MISMATCH IS NEVER RETRIED AND NEVER FALLS BACK TO ANOTHER URL: wrong bytes
#    from a mirror are an integrity event, not a transport hiccup. The file is deleted and the script exits 3;
#  * exits 0 only with a verified destination file, 1 when every attempt failed, 2 for a usage error, 3 for a mismatch.
#
# The URLs are alternate official download locations of the SAME release file. The checksum, not the URL, is what is
# trusted: a mirror that served different bytes would be rejected here.
#
# $FETCH_PROTO, $FETCH_ATTEMPTS, $FETCH_SLEEP, $FETCH_MAX_TIME and $FETCH_DEADLINE exist so that the tests
# (beta/proposed-ci/test_ci_tools.py) can run the script against a local server. The workflow sets none of them.
set -u

if [ "$#" -lt 3 ]; then
  echo "usage: fetch_git_source.sh <destination-file> <sha256> <url> [<url> ...]" >&2
  exit 2
fi
dest="$1"; expected="$2"; shift 2
case "$expected" in
  *[!0-9a-f]* | "") echo "fetch: the checksum must be 64 lowercase hexadecimal digits" >&2; exit 2 ;;
esac
if [ "${#expected}" -ne 64 ]; then echo "fetch: the checksum must be 64 lowercase hexadecimal digits" >&2; exit 2; fi

proto="${FETCH_PROTO:-=https}"
attempts="${FETCH_ATTEMPTS:-3}"
pause="${FETCH_SLEEP:-5}"
max_time="${FETCH_MAX_TIME:-90}"
deadline="${FETCH_DEADLINE:-900}"
part="$dest.part"

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

rm -f "$part"
start=$SECONDS
tried=0
for url in "$@"; do
  attempt=1
  while [ "$attempt" -le "$attempts" ]; do
    if [ $((SECONDS - start)) -ge "$deadline" ]; then
      echo "fetch: the ${deadline}s budget is used up after $tried attempt(s); giving up" >&2
      rm -f "$part"; exit 1
    fi
    tried=$((tried + 1))
    echo "fetch: attempt $attempt/$attempts of $url"
    curl --proto "$proto" --proto-redir "$proto" --tlsv1.2 --http1.1 --fail --silent --show-error --location \
         --max-redirs 3 --connect-timeout 20 --max-time "$max_time" --output "$part" "$url"
    status=$?
    if [ "$status" -eq 0 ]; then
      actual="$(sha256_of "$part")"
      if [ "$actual" = "$expected" ]; then
        mv -f "$part" "$dest"
        echo "fetch: verified $dest (sha256 $actual) from $url after $tried attempt(s)"
        exit 0
      fi
      rm -f "$part"
      echo "fetch: CHECKSUM MISMATCH for $url: expected $expected, got $actual. Not retried, no other URL tried." >&2
      exit 3
    fi
    echo "fetch: curl exit $status for $url (attempt $attempt/$attempts)" >&2
    rm -f "$part"
    if [ "$attempt" -lt "$attempts" ]; then sleep $((attempt * pause)); fi
    attempt=$((attempt + 1))
  done
done
echo "fetch: every attempt failed ($tried in total); no file was produced" >&2
exit 1
