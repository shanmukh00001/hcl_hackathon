param([string]$Deck, [string]$Pdf)  # usage: export_pdf.ps1 -Deck <pptx> -Pdf <pdf>
$app = New-Object -ComObject PowerPoint.Application  # drives the installed PowerPoint
$p = $app.Presentations.Open($Deck, $true, $false, $false)
$p.SaveAs($Pdf, 32)  # 32 = PDF format
$p.Close(); $app.Quit()
