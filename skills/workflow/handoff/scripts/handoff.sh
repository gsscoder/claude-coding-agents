#!/bin/sh
# handoff: resolves the snapshot path for the handoff skill, under <root>/.ai/sessions/
# Usage: handoff.sh snap[:tag] | handoff.sh restore[:tag] [branch] | handoff.sh clean; output and naming rules are documented in SKILL.md
# handoff.ps1 mirrors this file; after a change to either, check both print the same file name in one root
set -eu
export LC_ALL=C
die() { printf 'error: %s\n' "$1" >&2; exit 2; }
clean() { tr -cd 'A-Za-z0-9'; }
tagok() { case $1 in ''|*[!a-z0-9]*) return 1 ;; esac; [ ${#1} -le 32 ]; }
# splits a snapshot file name, <branch>-<nnnn>[-<tag>].md, into b, n, and t (empty without a tag); fails on any other name
parse() {
  s=${1%.md} b=${s%%-*} r=${s#*-}
  n=${r%%-*} t=${r#"$n"} t=${t#-}
  [ "$s" != "$1" ] && [ "$b" != "$s" ] || return 1
  case $b in ''|*[!A-Za-z0-9]*) return 1 ;; esac
  case $n in [0-9][0-9][0-9][0-9]) ;; *) return 1 ;; esac
  [ "$r" = "$n" ] || tagok "$t"
}

word=${1-}
mode=${word%%:*} tag=
if [ "$mode" != "$word" ]; then
  tag=${word#*:}
  case $tag in ''|*[!A-Za-z0-9]*) die "a tag is 1 to 32 letters or digits" ;; esac
  [ ${#tag} -le 32 ] || die "a tag is 1 to 32 letters or digits"
  tag=$(printf '%s' "$tag" | tr 'A-Z' 'a-z')
fi
case $mode in
  snap) [ $# -eq 1 ] || die "snap takes no argument" ;;
  restore) [ $# -le 2 ] || die "restore takes at most one argument, the branch" ;;
  clean) [ $# -eq 1 ] || die "clean takes no argument"; [ -z "$tag" ] || die "clean takes no tag" ;;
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
  # deletes snapshots older than 10 days, oldest first; keeps the newest of each branch and tag pair and never leaves fewer than 5
  total=0 removed=0 list=
  if [ -d "$dir" ]; then
    cd "$dir"
    for f in *-[0-9][0-9][0-9][0-9]*.md; do
      if parse "$f"; then total=$((total + 1)); fi
    done
    list=$(ls -tr)
  fi
  while IFS= read -r f; do
    [ "$removed" -lt $((total - 5)) ] || break
    parse "$f" || continue
    [ -n "$(find "./$f" -mmin +14400)" ] || continue
    newest=
    for g in "$b-"[0-9][0-9][0-9][0-9]"${t:+-$t}.md"; do if [ -e "$g" ]; then newest=$g; fi; done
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

# last: highest number of the branch over every tag; found: highest-numbered snapshot that matches the tag, any tag when none is given
last= found=
for f in "$dir/$branch-"[0-9][0-9][0-9][0-9]*.md; do
  parse "${f##*/}" || continue
  last=$n  # glob output is sorted and the number leads, so the last valid match holds the highest number
  if [ -z "$tag" ] || [ "$t" = "$tag" ]; then found=$f; fi
done

if [ "$mode" = restore ]; then
  [ -n "$found" ] || die "no handoff for branch $branch${tag:+ with tag $tag} in $dir"
  printf '%s\n' "$found"
  exit 0
fi

if [ -n "$last" ]; then
  next=$((1$last - 9999))  # the leading 1 keeps a zero-padded number such as 0010 from reading as octal
else
  next=0
fi
[ "$next" -le 9999 ] || die "no free number left: branch $branch already reached 9999 in $dir"
mkdir -p "$dir"
ignore="$top/.ai/.gitignore"
if [ -n "$git" ] && [ ! -e "$ignore" ]; then printf '*\n' > "$ignore"; fi
printf '%s/%s-%04d%s.md\n' "$dir" "$branch" "$next" "${tag:+-$tag}"
if [ -n "$git" ] && ! git -C "$top" check-ignore -q .ai/sessions/probe.md; then
  printf 'warning: %s\n' "the existing $ignore does not make Git ignore .ai/sessions/" >&2
fi
