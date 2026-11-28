-- Crystal Lock: the on/off switch for "lift the crystal out = lock the Mac".
-- It flips lock.txt on the Crystal Key's Pico (the CIRCUITPY drive).
-- Build the Desktop app with:
--   osacompile -o ~/Desktop/"Crystal Lock.app" ~/80Eggs/crystalkey/"Crystal Lock.applescript"

set lockFile to "/Volumes/CIRCUITPY/lock.txt"

try
	do shell script "test -d /Volumes/CIRCUITPY"
on error
	display dialog "The Crystal Key isn't plugged in, so the lock can't be switched." buttons {"OK"} default button 1 with title "Crystal Lock" with icon caution
	return
end try

set current to do shell script "tr -d ' \\n' < " & quoted form of lockFile & " 2>/dev/null || echo off"
if current is "on" then
	set newState to "off"
	set message to "Crystal lock is OFF." & return & return & "Taking the crystal out won't lock the Mac."
else
	set newState to "on"
	set message to "Crystal lock is ON." & return & return & "Taking the crystal out locks the Mac after 3 seconds."
end if

do shell script "printf %s " & newState & " > " & quoted form of lockFile & " && sync"
display dialog message buttons {"OK"} default button 1 with title "Crystal Lock" giving up after 4
