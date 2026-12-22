# Empêche la mise en veille tant que ce processus vit (aucun réglage Windows modifié). S'arrête seul après 12 h.
Add-Type -Name P -Namespace W -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
$fin = (Get-Date).AddHours(12)
while ((Get-Date) -lt $fin) { [void][W.P]::SetThreadExecutionState([uint32]2147483649); Start-Sleep 50 }
