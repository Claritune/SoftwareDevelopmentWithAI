#!/bin/bash
# stop: after a completed turn that edited project files, ask the agent
# to run the memory-auto-capture skill once.
input=$(cat)
conversation_id=$(echo "$input" | jq -r '.conversation_id // empty')
status=$(echo "$input" | jq -r '.status // empty')
loop_count=$(echo "$input" | jq -r '.loop_count // 0')
marker=".cursor/hooks/state/$conversation_id.dirty"

if [ "$status" = "completed" ] && [ "$loop_count" = "0" ] && [ -f "$marker" ]; then
  rm -f "$marker"
  jq -n '{followup_message: "Memory check: follow the memory-auto-capture skill (.cursor/skills/memory-auto-capture/SKILL.md) for the task you just finished."}'
  exit 0
fi

echo '{}'
exit 0
