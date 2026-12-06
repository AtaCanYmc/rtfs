Output assets/demo.gif

Set Shell "zsh"
Set FontSize 16
Set Width 1100
Set Height 640
Set Padding 24
Set Theme "Catppuccin Mocha"
Set TypingSpeed 45ms
Set Framerate 24

Hide
Type 'export PATH="$PWD/.venv/bin:$PATH" && clear'
Enter
Sleep 500ms
Show

Type 'rtfs search "The Matrix"'
Enter
Sleep 2s

Type 'rtfs stats "The Matrix"'
Enter
Sleep 3.5s

Type 'rtfs get "The Matrix" --format json --scene-range 1-1 | head -n 22'
Enter
Sleep 3.5s
