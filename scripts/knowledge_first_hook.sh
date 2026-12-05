#!/usr/bin/env bash
# UserPromptSubmit hook — the "knowledge-first" forcing function (notes/knowledge_system_design.md P2).
# Fixes "newborn regression": before BUILDING, the agent must search our experience + existing
# code instead of reinventing. Fires ONLY when the prompt reads as a build/change task (so chit-chat
# isn't nagged). Wired in .claude/settings.json under hooks.UserPromptSubmit. Fail-safe (exit 0).
set -uo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"

# The prompt text arrives as JSON on stdin ({"prompt": "..."} among other fields).
raw="$(cat 2>/dev/null || true)"
prompt="$(printf '%s' "$raw" | jq -r '.prompt // empty' 2>/dev/null || true)"
[ -z "$prompt" ] && exit 0

# Build/change intent only — EN + KO verbs. Skip pure questions / acks / status.
if ! printf '%s' "$prompt" | grep -qiE 'implement|build|create|add |写|refactor|rewrite|new script|new flag|wire|hook up|fix |patch|make (a|the|it)|만들|구현|작성|고쳐|고치|바꿔|추가|새로|짜(줘|라)|빌드|리팩'; then
  exit 0
fi

read -r -d '' msg <<'EOF'
🧠 KNOWLEDGE-FIRST (before you build/choose an approach — our edge is experience+records, don't start from scratch):
1. SEARCH our experience:  python3 scripts/knowledge_search.py "<this task in a few words>"
2. CHECK what already exists:  notes/AGENT_REGISTRY.md (which module) · notes/ENV_FLAGS.md (a knob may exist) · scripts/CATALOG.md (a script may exist) — then grep the code.
3. BUILD ON what you find (reuse/extend), and SAY what you found + what you're reusing. If nothing fits, say so, then build.
(Real misses this guards: rewriting build_bumpers.py in PIL; inventing RF_XFADE_LEN_CAP when RF_CHAIN_TRANSITION existed; re-learning "don't reinvent the brand layer" already in notes.)
EOF

jq -n --arg msg "$msg" '{
  hookSpecificOutput: { hookEventName: "UserPromptSubmit", additionalContext: $msg }
}' 2>/dev/null || true
exit 0
