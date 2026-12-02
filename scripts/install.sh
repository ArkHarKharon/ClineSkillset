#!/usr/bin/env bash
# ClineSkillset installer for macOS / Linux.
#
# Links (default) or copies the repository rules and skills into the places
# Cline reads them from:
#   rules  : ~/Documents/Cline/Rules
#   skills : ~/.cline/skills/<skill-name>
#
# Usage:
#   ./scripts/install.sh              # create symlinks (backs up existing folders)
#   ./scripts/install.sh --check      # dry run, exit code 1 if action is needed
#   ./scripts/install.sh --copy       # copy files instead of linking
#   ./scripts/install.sh --uninstall  # remove links, restore latest backups
#   ./scripts/install.sh --repo /path/to/ClineSkillset
set -u

MODE="link"
ACTION="install"
REPO=""
PROBLEMS=0

usage() {
    sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --check)     ACTION="check" ;;
        --copy)      MODE="copy" ;;
        --uninstall) ACTION="uninstall" ;;
        --repo)      shift; REPO="${1:-}" ;;
        -h|--help)   usage; exit 0 ;;
        *)           echo "unknown option: $1" >&2; usage >&2; exit 64 ;;
    esac
    shift
done

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
[ -n "$REPO" ] || REPO=$(dirname "$SCRIPT_DIR")
REPO=$(cd "$REPO" && pwd)

RULES_SRC="$REPO/rules"
SKILLS_SRC="$REPO/skills"
RULES_DST="$HOME/Documents/Cline/Rules"
SKILLS_DST="$HOME/.cline/skills"
STAMP=$(date +%Y%m%d-%H%M%S)

report() { # state path [detail]
    printf '  [%-9s] %s\n' "$1" "$2"
    if [ -n "${3:-}" ]; then printf '              %s\n' "$3"; fi
    case "$1" in
        MISSING|NOT-LINK|STALE|DIFF|BROKEN|ERROR) PROBLEMS=$((PROBLEMS + 1)) ;;
    esac
}

backup_path() { # path -> prints backup path
    local path="$1" bak="$1.bak-$STAMP" n=2
    while [ -e "$bak" ]; do bak="$path.bak-$STAMP-$n"; n=$((n + 1)); done
    mv "$path" "$bak" && printf '%s' "$bak"
}

copy_tree() { # src dst
    mkdir -p "$2" || return 1
    ( cd "$1" && tar --exclude='__pycache__' -cf - . ) | ( cd "$2" && tar -xf - )
}

tree_diff() { # src dst [ignore_extra] -> prints differences, one per line
    local src="$1" dst="$2" ignore_extra="${3:-0}" out
    out=$(diff -r -q -x '__pycache__' "$src" "$dst" 2>&1)
    if [ "$ignore_extra" = "1" ]; then
        out=$(printf '%s\n' "$out" | grep -v "^Only in $dst" || true)
    fi
    printf '%s\n' "$out" | grep -v '^$' || true
}

count_lines() { # stdin -> number of non-empty lines
    grep -c . || true
}

install_link() { # kind link target
    local kind="$1" link="$2" target="$3" current backup
    if [ ! -d "$target" ]; then
        report ERROR "$link" "source folder missing: $target"
        return
    fi
    if [ -L "$link" ]; then
        current=$(readlink "$link")
        if [ "$current" = "$target" ]; then
            report OK "$link" "already linked to repository"
            return
        fi
        if [ "$ACTION" = "check" ]; then
            report STALE "$link" "link points to $current"
            return
        fi
        rm -f "$link"
        report RELINKED "$link" "old link pointed to $current"
    elif [ -e "$link" ]; then
        if [ "$ACTION" = "check" ]; then
            report NOT-LINK "$link" "real folder: would be backed up and linked"
            return
        fi
        backup=$(backup_path "$link")
        report BACKUP "$link" "saved as $(basename "$backup")"
    fi
    mkdir -p "$(dirname "$link")"
    ln -s "$target" "$link"
    report LINK "$link" "-> $target"
}

install_copy() { # dst src [ignore_extra]
    local dst="$1" src="$2" ignore_extra="${3:-0}" diff n
    if [ -L "$dst" ]; then
        if [ "$ACTION" = "check" ]; then
            report STALE "$dst" "link, copy mode needs a real folder"
            return
        fi
        rm -f "$dst"
        report UNLINKED "$dst" "link removed"
    fi
    if [ ! -d "$dst" ]; then
        if [ "$ACTION" = "check" ]; then
            report MISSING "$dst" "folder not found"
            return
        fi
        copy_tree "$src" "$dst"
        report COPIED "$dst" "created from repository"
        return
    fi
    diff=$(tree_diff "$src" "$dst" "$ignore_extra")
    n=$(printf '%s\n' "$diff" | count_lines)
    if [ "$n" = "0" ]; then
        report OK "$dst" "identical to repository"
        return
    fi
    if [ "$ACTION" = "check" ]; then
        report DIFF "$dst" "$n difference(s): $(printf '%s\n' "$diff" | head -n 5 | tr '\n' ';')"
        return
    fi
    copy_tree "$src" "$dst"
    report COPIED "$dst" "$n difference(s) synced"
}

uninstall_link() { # link
    local link="$1" old backup
    if [ -L "$link" ]; then
        old=$(readlink "$link")
        rm -f "$link"
        backup=$(ls -1d "$link".bak-* 2>/dev/null | sort | tail -n 1 || true)
        if [ -n "$backup" ] && [ -e "$backup" ]; then
            mv "$backup" "$link"
            report RESTORED "$link" "backup $(basename "$backup") is back"
        else
            report UNLINKED "$link" "link to $old removed, no backup found"
        fi
    elif [ -d "$link" ]; then
        report SKIPPED "$link" "real folder, not a link - left untouched"
    else
        report MISSING "$link" "nothing to remove"
    fi
}

# ---------- main ----------

if [ ! -d "$RULES_SRC" ] || [ ! -d "$SKILLS_SRC" ]; then
    echo "Repository not found at '$REPO' (expected rules/ and skills/). Use --repo <path>." >&2
    exit 66
fi

case "$ACTION" in
    check)     LABEL="CHECK ONLY - nothing will be changed" ;;
    uninstall) LABEL="UNINSTALL" ;;
    *)         LABEL="MODE=$MODE" ;;
esac

echo
echo "ClineSkillset / $LABEL"
echo "  repository : $REPO"
echo "  rules      : $RULES_DST"
echo "  skills     : $SKILLS_DST"
echo

if [ "$ACTION" = "uninstall" ]; then
    uninstall_link "$RULES_DST"
    for dir in "$SKILLS_SRC"/*/; do
        [ -f "${dir}SKILL.md" ] || continue
        uninstall_link "$SKILLS_DST/$(basename "$dir")"
    done
elif [ "$MODE" = "link" ]; then
    install_link rules "$RULES_DST" "$RULES_SRC"
    for dir in "$SKILLS_SRC"/*/; do
        [ -f "${dir}SKILL.md" ] || continue
        install_link skill "$SKILLS_DST/$(basename "$dir")" "${dir%/}"
    done
else
    install_copy "$RULES_DST" "$RULES_SRC" 1
    for dir in "$SKILLS_SRC"/*/; do
        [ -f "${dir}SKILL.md" ] || continue
        install_copy "$SKILLS_DST/$(basename "$dir")" "${dir%/}"
    done
fi

echo
if [ "$PROBLEMS" -gt 0 ] && [ "$ACTION" = "check" ]; then
    echo "Result: $PROBLEMS place(s) need attention. Run the script without --check to fix."
    exit 1
fi
if [ "$PROBLEMS" -gt 0 ]; then
    echo "Result: $PROBLEMS problem(s) above."
    exit 2
fi
echo "Result: everything is in place. Restart the Cline window to pick up rules and skills."
exit 0

