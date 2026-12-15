# hands_testbed.ps1 - throw-away WinForms window for the focus-free hands rehearsal
# (.superpowers/sdd/2026-12-11-limit-run/FOCUS_FREE_HANDS_DESIGN.md section 5, T1).
# Every control event and every Form Activated / Deactivate is logged with a wall-clock time to a JSONL file, so a
# rehearsal can prove a hand acted WITHOUT activating the window (no Activated event) or touching anything else.
# Usage: powershell -NoProfile -STA -File tools/hands_testbed.ps1 -Log <path.jsonl> [-X 0 -Y 0]
param([Parameter(Mandatory = $true)][string]$Log, [int]$X = 40, [int]$Y = 40)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

function Write-Event([string]$what, [string]$detail = "") {
    $t = [DateTimeOffset]::Now.ToUnixTimeMilliseconds() / 1000.0
    $line = (@{ t = $t; ev = $what; detail = $detail } | ConvertTo-Json -Compress)
    [System.IO.File]::AppendAllText($Log, $line + "`n", [System.Text.Encoding]::UTF8)
}

$f = New-Object System.Windows.Forms.Form
$f.Text = "LucyHandsTestbed"
$f.StartPosition = "Manual"
$f.Location = New-Object System.Drawing.Point($X, $Y)
$f.Size = New-Object System.Drawing.Size(460, 420)
$f.Add_Activated({ Write-Event "Activated" })
$f.Add_Deactivate({ Write-Event "Deactivate" })

$btn = New-Object System.Windows.Forms.Button
$btn.Text = "Kaydet"; $btn.Name = "Kaydet"; $btn.Location = "10,10"; $btn.Size = "120,30"
$btn.Add_Click({ Write-Event "Click" "Kaydet" })
$f.Controls.Add($btn)

$chk = New-Object System.Windows.Forms.CheckBox
$chk.Text = "Otomatik"; $chk.Name = "Otomatik"; $chk.Location = "10,50"; $chk.Size = "160,24"
$chk.Add_CheckedChanged({ Write-Event "Checked" ("Otomatik=" + $chk.Checked) })
$f.Controls.Add($chk)

$r1 = New-Object System.Windows.Forms.RadioButton
$r1.Text = "Dusuk"; $r1.Name = "Dusuk"; $r1.Location = "10,80"; $r1.Size = "100,24"; $r1.Checked = $true
$r2 = New-Object System.Windows.Forms.RadioButton
$r2.Text = "Yuksek"; $r2.Name = "Yuksek"; $r2.Location = "120,80"; $r2.Size = "100,24"
$r2.Add_CheckedChanged({ if ($r2.Checked) { Write-Event "Radio" "Yuksek" } })
$f.Controls.Add($r1); $f.Controls.Add($r2)

$cmb = New-Object System.Windows.Forms.ComboBox
$cmb.Name = "Kalite"; $cmb.AccessibleName = "Kalite"; $cmb.Location = "10,115"; $cmb.Size = "160,24"
$cmb.DropDownStyle = "DropDownList"; [void]$cmb.Items.AddRange(@("Orta", "Ultra", "Kapali")); $cmb.SelectedIndex = 0
$cmb.Add_SelectedIndexChanged({ Write-Event "Combo" ("Kalite=" + $cmb.SelectedItem) })
$f.Controls.Add($cmb)

$lst = New-Object System.Windows.Forms.ListBox
$lst.Name = "Liste"; $lst.AccessibleName = "Liste"; $lst.Location = "10,150"; $lst.Size = "160,70"
[void]$lst.Items.AddRange(@("Elma", "Armut", "Kiraz"))
$lst.Add_SelectedIndexChanged({ Write-Event "ListSelect" ("" + $lst.SelectedItem) })
$lst.Add_DoubleClick({ Write-Event "ListDouble" ("" + $lst.SelectedItem) })
$f.Controls.Add($lst)

$tabs = New-Object System.Windows.Forms.TabControl
$tabs.Location = "200,10"; $tabs.Size = "230,120"
$p1 = New-Object System.Windows.Forms.TabPage; $p1.Text = "Genel"
$p2 = New-Object System.Windows.Forms.TabPage; $p2.Text = "Gelismis"
$tabs.TabPages.Add($p1); $tabs.TabPages.Add($p2)
$tabs.Add_SelectedIndexChanged({ Write-Event "Tab" $tabs.SelectedTab.Text })
$f.Controls.Add($tabs)

$txt = New-Object System.Windows.Forms.TextBox
$txt.Name = "Not"; $txt.AccessibleName = "Not"; $txt.Location = "200,150"; $txt.Size = "230,24"
$txt.Add_TextChanged({ Write-Event "Text" $txt.Text })
$f.Controls.Add($txt)

$modal = New-Object System.Windows.Forms.Button
$modal.Text = "Uyari"; $modal.Name = "Uyari"; $modal.Location = "200,190"; $modal.Size = "120,30"
$modal.Add_Click({ Write-Event "Click" "Uyari"; [void][System.Windows.Forms.MessageBox]::Show("Deneme uyarisi", "LucyTestbedUyari") })
$f.Controls.Add($modal)

Write-Event "Ready" ("" + $PID)
[void]$f.ShowDialog()
Write-Event "Closed"
