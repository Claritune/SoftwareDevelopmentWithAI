#!/bin/bash
# afterFileEdit: remember that this conversation changed project files,
# so the stop hook knows a memory check is worthwhile.
input=$(cat)
conversation_id=$(echo "$input" | jq -r '.conversation_id // empty')
file_path=$(echo "$input" | jq -r '.file_path // empty')

# Edits to memory itself must not re-trigger capture, or it would loop.
case "$file_path" in
  .memory/*|*/.memory/*) exit 0 ;;
esac

if [ -n "$conversation_id" ]; then
  mkdir -p .cursor/hooks/state
  touch ".cursor/hooks/state/$conversation_id.dirty"
fi
exit 0
