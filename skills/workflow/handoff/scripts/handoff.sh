#!/bin/sh
# handoff: resolves the snapshot path for the handoff skill, under <root>/.ai/sessions/
# Usage: handoff.sh snap | handoff.sh restore [branch] | handoff.sh clean; output and naming rules are documented in SKILL.md
# handoff.ps1 mirrors this file; after a change to either, check both print the same file name in one root
set -eu
export LC_ALL=C
die() { printf 'error: %s\n' "$1" >&2; exit 2; }
clean() { tr -cd 'A-Za-z0-9'; }

mode=${1-}
case $mode in
  snap) [ $# -eq 1 ] || die "snap takes no argument" ;;
  restore) [ $# -le 2 ] || die "restore takes at most one argument, the branch" ;;
  clean) [ $# -eq 1 ] || die "clean takes no argument" ;;
  *) die "expected snap, restore, or clean" ;;
esac
if top=$(git rev-parse --show-toplevel 2>/dev/null); then git=1; else top=$PWD; git=; fi
if [ $# -eq 2 ]; then
  branch=$(printf '%s' "$2" | clean)
else
  branch=$(git symbolic-ref --short -q HEAD 2>/dev/null | clean)
fi
[ -n "$branch" ] || branch=nobranch
dir="$top/.ai/sessions"

if [ "$mode" = clean ]; then
  # deletes snapshots older than 10 days, oldest first; keeps the newest of each branch and never leaves fewer than 5
  total=0 removed=0 list=
  if [ -d "$dir" ]; then
    cd "$dir"
    for f in *-[0-9][0-9][0-9][0-9].md; do
      case ${f%-????.md} in ''|*[!A-Za-z0-9]*) ;; *) if [ -e "$f" ]; then total=$((total + 1)); fi ;; esac
    done
    list=$(ls -tr)
  fi
  while IFS= read -r f; do
    [ "$removed" -lt $((total - 5)) ] || break
    case $f in *-[0-9][0-9][0-9][0-9].md) ;; *) continue ;; esac
    b=${f%-????.md}
    case $b in ''|*[!A-Za-z0-9]*) continue ;; esac
    [ -n "$(find "./$f" -mmin +14400)" ] || continue
    newest=
    for g in "$b-"[0-9][0-9][0-9][0-9].md; do if [ -e "$g" ]; then newest=$g; fi; done
    [ "$f" != "$newest" ] || continue
    rm -- "$f"
    printf 'removed %s/%s\n' "$dir" "$f"
    removed=$((removed + 1))
  done <<EOF
$list
EOF
  printf 'kept %s\n' $((total - removed))
  exit 0
fi

last=
for f in "$dir/$branch-"[0-9][0-9][0-9][0-9].md; do
  if [ -e "$f" ]; then last=$f; fi  # glob output is sorted, so the last match holds the highest number
done

if [ "$mode" = restore ]; then
  [ -n "$last" ] || die "no handoff for branch $branch in $dir"
  printf '%s\n' "$last"
  exit 0
fi

if [ -n "$last" ]; then
  last=${last%.md}
  next=$((1${last##*-} - 9999))  # the leading 1 keeps a zero-padded number such as 0010 from reading as octal
else
  next=0
fi
[ "$next" -le 9999 ] || die "no free number left: $dir/$branch-9999.md already exists"
mkdir -p "$dir"
ignore="$top/.ai/.gitignore"
if [ -n "$git" ] && [ ! -e "$ignore" ]; then printf '*\n' > "$ignore"; fi
printf '%s/%s-%04d.md\n' "$dir" "$branch" "$next"
if [ -n "$git" ] && ! git -C "$top" check-ignore -q .ai/sessions/probe.md; then
  printf 'warning: %s\n' "the existing $ignore does not make Git ignore .ai/sessions/" >&2
fi
