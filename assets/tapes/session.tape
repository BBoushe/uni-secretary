# Records the tmux session "demo" (server -L demo) while you drive Claude in it; see README > Development.
# Run from the repo root: vhs assets/tapes/session.tape. It stops when the pane shows DEMO-END.
Output "session.mp4"
Set Shell bash
Set FontSize 18
Set Width 1400
Set Height 860
Set Padding 24
Set Theme "Catppuccin Mocha"
Set WindowBar Colorful
Set Framerate 15
Set WaitTimeout 90m
Hide
Type "tmux -L demo attach -t demo" Enter
Sleep 2s
Show
Wait+Screen /DEMO-END/
