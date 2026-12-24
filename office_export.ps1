param(
  [Parameter(Mandatory=$true)][string]$Source,
  [Parameter(Mandatory=$true)][string]$Destination
)
$ErrorActionPreference='Stop'
$Source=[IO.Path]::GetFullPath($Source)
$Destination=[IO.Path]::GetFullPath($Destination)
if ([IO.Path]::GetDirectoryName($Source) -ne [IO.Path]::GetDirectoryName($Destination)) { exit 1 }
$kind=[IO.Path]::GetExtension($Source).ToLowerInvariant()
$app=$null
$doc=$null
$mine=$false
$oldSecurity=$null
$oldAlerts=$null
$ok=$false
try {
  switch ($kind) {
    '.docx' {
      $app=New-Object -ComObject Word.Application
      if($app.Documents.Count -ne 0){ Write-Output 'OFFICE_BUSY'; break }
      $mine=$true
      $oldSecurity=$app.AutomationSecurity; $app.AutomationSecurity=3
      $oldAlerts=$app.DisplayAlerts; $app.DisplayAlerts=0
      $doc=$app.Documents.Open($Source,$false,$true,$false)
      $doc.ExportAsFixedFormat($Destination,17)
      $ok=$true
    }
    '.pptx' {
      $app=New-Object -ComObject PowerPoint.Application
      if($app.Presentations.Count -ne 0){ Write-Output 'OFFICE_BUSY'; break }
      $mine=$true
      $oldSecurity=$app.AutomationSecurity; $app.AutomationSecurity=3
      $oldAlerts=$app.DisplayAlerts; $app.DisplayAlerts=1
      $doc=$app.Presentations.Open($Source,-1,0,0)
      $doc.SaveAs($Destination,32)
      $ok=$true
    }
    '.xlsx' {
      $app=New-Object -ComObject Excel.Application
      if($app.Workbooks.Count -ne 0){ Write-Output 'OFFICE_BUSY'; break }
      $mine=$true
      $oldSecurity=$app.AutomationSecurity; $app.AutomationSecurity=3
      $oldAlerts=$app.DisplayAlerts; $app.DisplayAlerts=$false
      $doc=$app.Workbooks.Open($Source,0,$true)
      $doc.ExportAsFixedFormat(0,$Destination,0,$true,$false)
      $ok=$true
    }
    default { exit 1 }
  }
} catch { Write-Output 'OFFICE_EXPORT_FAILED' }
finally {
  if($doc){
    try { if($kind -eq '.pptx'){$doc.Close()} else {$doc.Close(0)} } catch {}
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
  }
  if($app -and $mine){
    try { if($null -ne $oldSecurity){$app.AutomationSecurity=$oldSecurity} } catch {}
    try { if($null -ne $oldAlerts){$app.DisplayAlerts=$oldAlerts} } catch {}
    try { $app.Quit() } catch {}
  }
  if($app){[void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)}
}
if($ok -and (Test-Path -LiteralPath $Destination)){exit 0}
exit 1