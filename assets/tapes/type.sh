#!/bin/bash
# type.sh "<text>": types into the demo tmux pane one character at a time
t="$1"; for ((i=0;i<${#t};i++)); do tmux -L demo send-keys -l -- "${t:$i:1}"; sleep 0.045; done
