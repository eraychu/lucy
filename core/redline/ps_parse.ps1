using namespace System.Management.Automation.Language
# Lucy kırmızı çizgi — PowerShell AYRIŞTIRMA sunucusu (Adım 4, Görev 4; `core/redline/shell.py` sıcak tutar).
#
# Protokol: stdin'den her satır bir JSON istek ({"id": n, "op": "parse", "command": "..."}), stdout'a her satır bir
# JSON cevap (yalnız ASCII; ASCII dışı karakterler \uXXXX). Açılışta {"ready": true} yazar.
#
# KOMUT ÇALIŞTIRILMAZ: yalnız `Parser.ParseInput` (AST), `StaticParameterBinder.BindCommand` (statik parametre bağlama)
# ve `Get-Command` (ad çözümü: diğer ad → cmdlet, uygulama yolu) kullanılır. Hiçbir komut, betik bloğu ya da ifade
# değerlendirilmez. Karar burada verilmez; bu süreç yalnız yapısal özet üretir (anlam tablosu shell.py'dedir).
#
# Bilinen yan etki: `Get-Command` (ve statik bağlayıcı) bir adı çözmek için modülü OTOMATİK İÇE AKTARABİLİR — kurulu
# (PSModulePath'teki) modülün kodu bu ayrıştırıcı süreçte çalışır (ör. Storage modülü, ilk çözümde ~0.8 sn). Eray'ın
# komutu çalıştırılmaz; yalnız kurulu modüllerin yüklenme kodu çalışır (salt okunur sayıldı).
# NameCache "bulunamadı" sonucunu da süreç yeniden başlayana dek saklar: sonradan kurulan bir komut o zamana dek
# "bulunamadı" (→ opak, fail-closed) kalır.

$ErrorActionPreference = 'Stop'
Set-StrictMode -Off
$script:NameCache = @{}
# Çekirdek cmdlet modülleri baştan yüklenir: diğer adların (cd, rm, gci …) hedefi soğuk süreçte de çözülsün.
Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility -ErrorAction SilentlyContinue

function Get-LucyId($map, $ast) {
    if ($null -ne $ast -and $map.ContainsKey($ast)) { return $map[$ast] }
    return -1
}

function Get-LucyInnerCommands($ast) {
    # Parantez / alt ifade içindeki DOĞRUDAN komutlar (iç betik bloklarındakiler hariç).
    $ids = [System.Collections.Generic.List[object]]::new()
    if ($null -eq $ast) { return ,$ids }
    $found = $ast.FindAll({ param($n) $n -is [CommandAst] }, $false)
    foreach ($c in $found) { $ids.Add((Get-LucyId $script:CmdIds $c)) }
    return ,$ids
}

function ConvertTo-LucyVal($a, [int]$depth = 0) {
    if ($null -eq $a) { return $null }
    if ($depth -gt 8) { return @{ k = 'other'; t = $a.Extent.Text; type = 'derin' } }
    $d = $depth + 1
    if ($a -is [StringConstantExpressionAst]) {
        return @{ k = 'const'; v = $a.Value; q = $a.StringConstantType.ToString(); t = $a.Extent.Text }
    }
    if ($a -is [ExpandableStringExpressionAst]) {
        $parts = [System.Collections.Generic.List[object]]::new()
        foreach ($n in $a.NestedExpressions) {
            if ($n -is [VariableExpressionAst]) { $parts.Add(@{ t = $n.Extent.Text; var = $n.VariablePath.UserPath }) }
            else { $parts.Add(@{ t = $n.Extent.Text; var = $null }) }
        }
        return @{ k = 'exp'; v = $a.Value; parts = $parts; t = $a.Extent.Text }
    }
    if ($a -is [ConstantExpressionAst]) {
        $v = $a.Value
        if ($v -is [string] -or $v -is [bool] -or $v -is [int] -or $v -is [long] -or $v -is [double]) {
            return @{ k = 'num'; v = $v; t = $a.Extent.Text }
        }
        return @{ k = 'num'; v = [string]$v; t = $a.Extent.Text }
    }
    if ($a -is [VariableExpressionAst]) {
        return @{ k = 'var'; name = $a.VariablePath.UserPath; splat = $a.Splatted; t = $a.Extent.Text }
    }
    if ($a -is [InvokeMemberExpressionAst]) {
        return @{ k = 'call'; id = (Get-LucyId $script:CallIds $a); t = $a.Extent.Text }
    }
    if ($a -is [MemberExpressionAst]) {
        $m = $null
        if ($a.Member -is [StringConstantExpressionAst]) { $m = $a.Member.Value }
        return @{ k = 'member'; expr = (ConvertTo-LucyVal $a.Expression $d); member = $m; static = $a.Static; t = $a.Extent.Text }
    }
    if ($a -is [ArrayLiteralAst]) {
        $items = [System.Collections.Generic.List[object]]::new()
        foreach ($e in $a.Elements) { $items.Add((ConvertTo-LucyVal $e $d)) }
        return @{ k = 'array'; items = $items; t = $a.Extent.Text }
    }
    if ($a -is [ParenExpressionAst] -or $a -is [SubExpressionAst] -or $a -is [ArrayExpressionAst]) {
        $inner = $null
        $pipe = $null
        if ($a -is [ParenExpressionAst]) { $pipe = $a.Pipeline }
        if ($pipe -is [PipelineAst] -and $pipe.PipelineElements.Count -eq 1 -and $pipe.PipelineElements[0] -is [CommandExpressionAst]) {
            $inner = ConvertTo-LucyVal $pipe.PipelineElements[0].Expression $d
        }
        return @{ k = 'paren'; cmds = (Get-LucyInnerCommands $a); expr = $inner; t = $a.Extent.Text }
    }
    if ($a -is [BinaryExpressionAst]) {
        return @{ k = 'binop'; op = $a.Operator.ToString(); l = (ConvertTo-LucyVal $a.Left $d); r = (ConvertTo-LucyVal $a.Right $d); t = $a.Extent.Text }
    }
    if ($a -is [ConvertExpressionAst]) {
        return @{ k = 'convert'; type = $a.Type.TypeName.FullName; expr = (ConvertTo-LucyVal $a.Child $d); t = $a.Extent.Text }
    }
    if ($a -is [TypeExpressionAst]) {
        return @{ k = 'type'; type = $a.TypeName.FullName; t = $a.Extent.Text }
    }
    if ($a -is [ScriptBlockExpressionAst]) {
        return @{ k = 'sb'; t = $a.Extent.Text }
    }
    if ($a -is [HashtableAst]) {
        $keys = [System.Collections.Generic.List[object]]::new()
        $vals = @{}
        foreach ($kv in $a.KeyValuePairs) {
            $kn = $null
            if ($kv.Item1 -is [StringConstantExpressionAst]) { $kn = $kv.Item1.Value }
            $keys.Add($kn)
            if ($null -ne $kn) {
                $vx = $null
                $st = $kv.Item2
                if ($st -is [PipelineAst] -and $st.PipelineElements.Count -eq 1 -and $st.PipelineElements[0] -is [CommandExpressionAst]) {
                    $vx = ConvertTo-LucyVal $st.PipelineElements[0].Expression $d
                }
                $vals[$kn] = $vx
            }
        }
        return @{ k = 'hash'; keys = $keys; vals = $vals; t = $a.Extent.Text }
    }
    if ($a -is [CommandParameterAst]) {
        return @{ k = 'param'; name = $a.ParameterName; arg = (ConvertTo-LucyVal $a.Argument $d); t = $a.Extent.Text }
    }
    if ($a -is [UnaryExpressionAst]) {
        return @{ k = 'other'; t = $a.Extent.Text; type = 'UnaryExpressionAst' }
    }
    return @{ k = 'other'; t = $a.Extent.Text; type = $a.GetType().Name }
}

function Resolve-LucyName([string]$name) {
    if ([string]::IsNullOrEmpty($name)) { return $null }
    $key = $name.ToLowerInvariant()
    if ($script:NameCache.ContainsKey($key)) { return $script:NameCache[$key] }
    $r = $null
    $complete = $true
    # Joker karakterli ya da yol biçimli adlar çözülmez (shell.py uzantı/yol yapısından karar verir).
    if ($name.IndexOfAny([char[]]'*?[]\/') -lt 0) {
        $c = Get-Command -Name $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $c) {
            $res = $c
            if ($c.CommandType -eq 'Alias') {
                $res = $c.ResolvedCommand
                # Hedef modül henüz yüklenmemişse ResolvedCommand boş gelir (soğuk süreçte ilk `cd`): tanımdan çöz.
                if ($null -eq $res -and -not [string]::IsNullOrEmpty($c.Definition)) {
                    $res = Get-Command -Name $c.Definition -ErrorAction SilentlyContinue | Select-Object -First 1
                }
            }
            $src = $null; $tn = $null; $tt = $null; $mod = $null
            if ($null -ne $res) {
                $tn = $res.Name; $tt = $res.CommandType.ToString(); $mod = $res.ModuleName
                if ($res.CommandType -eq 'Application' -or $res.CommandType -eq 'ExternalScript') { $src = $res.Source }
            }
            elseif ($c.CommandType -eq 'Alias') {
                $tn = $c.Definition          # kısmi sonuç: tür bilinmiyor; ÖNBELLEĞE ALINMAZ
                $complete = $false
            }
            $r = @{ type = $c.CommandType.ToString(); name = $c.Name; target = $tn; target_type = $tt; source = $src; module = $mod }
        }
    }
    if ($complete) { $script:NameCache[$key] = $r }
    return $r
}

function Get-LucyRedirections($node) {
    $out = [System.Collections.Generic.List[object]]::new()
    foreach ($r in $node.Redirections) {
        if ($r -is [FileRedirectionAst]) {
            $out.Add(@{ append = $r.Append; stream = $r.FromStream.ToString(); target = (ConvertTo-LucyVal $r.Location) })
        }
    }
    return ,$out
}

function Test-LucyTopLevel($ast) {
    # Koşulsuz, sırayla çalışan üst düzey deyim mi (if / döngü / switch / try / trap / betik bloğu / işlev / başka komutun
    # argümanı İÇİNDE değil). shell.py çalışma klasörü değişimini yalnız üst düzeyde izler (fail-closed).
    $p = $ast.Parent
    while ($null -ne $p) {
        if ($p -is [IfStatementAst] -or $p -is [LoopStatementAst] -or $p -is [SwitchStatementAst] -or
            $p -is [TryStatementAst] -or $p -is [TrapStatementAst] -or $p -is [ScriptBlockExpressionAst] -or
            $p -is [FunctionDefinitionAst] -or $p -is [CommandAst] -or $p -is [DataStatementAst]) { return $false }
        $p = $p.Parent
    }
    return $true
}

function Get-LucyParentCommand($ast) {
    $p = $ast.Parent
    while ($null -ne $p) {
        if ($p -is [CommandAst]) { return (Get-LucyId $script:CmdIds $p) }
        $p = $p.Parent
    }
    return -1
}

function Invoke-LucyParse([string]$command) {
    $tokens = $null; $errors = $null
    $ast = [Parser]::ParseInput($command, [ref]$tokens, [ref]$errors)
    $errs = [System.Collections.Generic.List[object]]::new()
    foreach ($e in $errors) { $errs.Add($e.Message) }

    $cmdAsts = $ast.FindAll({ param($n) $n -is [CommandAst] }, $true)
    $callAsts = $ast.FindAll({ param($n) $n -is [InvokeMemberExpressionAst] }, $true)
    $pipeAsts = $ast.FindAll({ param($n) $n -is [PipelineAst] }, $true)
    $script:CmdIds = [System.Collections.Generic.Dictionary[object, int]]::new()
    $script:CallIds = [System.Collections.Generic.Dictionary[object, int]]::new()
    $pipeIds = [System.Collections.Generic.Dictionary[object, int]]::new()
    $i = 0; foreach ($c in $cmdAsts) { $script:CmdIds[$c] = $i; $i++ }
    $i = 0; foreach ($c in $callAsts) { $script:CallIds[$c] = $i; $i++ }
    $i = 0; foreach ($p in $pipeAsts) { $pipeIds[$p] = $i; $i++ }

    $pipes = [System.Collections.Generic.List[object]]::new()
    foreach ($p in $pipeAsts) {
        $els = [System.Collections.Generic.List[object]]::new()
        foreach ($el in $p.PipelineElements) {
            if ($el -is [CommandAst]) { $els.Add(@{ cmd = (Get-LucyId $script:CmdIds $el) }) }
            elseif ($el -is [CommandExpressionAst]) {
                $els.Add(@{ cmd = -1; expr = (ConvertTo-LucyVal $el.Expression); redir = (Get-LucyRedirections $el) })
            }
            else { $els.Add(@{ cmd = -1; expr = @{ k = 'other'; t = $el.Extent.Text; type = $el.GetType().Name } }) }
        }
        $pipes.Add(@{ id = $pipeIds[$p]; els = $els; t = $p.Extent.Text })
    }

    $cmds = [System.Collections.Generic.List[object]]::new()
    foreach ($c in $cmdAsts) {
        $first = $c.CommandElements[0]
        $name = $c.GetCommandName()
        $escaped = $false
        if ($first -is [StringConstantExpressionAst] -and $first.Extent.Text.Contains('`')) { $escaped = $true }
        $pipeId = -1; $pos = -1
        if ($c.Parent -is [PipelineAst]) {
            $pipeId = Get-LucyId $pipeIds $c.Parent
            $pos = $c.Parent.PipelineElements.IndexOf($c)
        }
        $els = [System.Collections.Generic.List[object]]::new()
        for ($j = 1; $j -lt $c.CommandElements.Count; $j++) { $els.Add((ConvertTo-LucyVal $c.CommandElements[$j])) }
        $resolved = $null
        if ($first -is [StringConstantExpressionAst] -and -not $escaped) { $resolved = Resolve-LucyName $name }
        $bound = @{}
        $bindErr = $null
        if ($null -ne $resolved -and $resolved.target_type -ne 'Application' -and $resolved.target_type -ne 'ExternalScript') {
            try {
                $br = [StaticParameterBinder]::BindCommand($c, $true)
                foreach ($k in $br.BoundParameters.Keys) {
                    $b = $br.BoundParameters[$k]
                    if ($null -eq $b.Value -or $b.Value -is [CommandParameterAst]) {
                        $sw = $true
                        if ($b.ConstantValue -is [bool]) { $sw = $b.ConstantValue }
                        $bound[$k] = @{ sw = $sw }
                    }
                    else { $bound[$k] = @{ v = (ConvertTo-LucyVal $b.Value) } }
                }
                if ($br.BindingExceptions.Count -gt 0) {
                    $msgs = [System.Collections.Generic.List[object]]::new()
                    foreach ($k in $br.BindingExceptions.Keys) { $msgs.Add([string]$k) }
                    $bindErr = ($msgs -join ', ')
                }
            }
            catch { $bindErr = $_.Exception.GetType().Name }
        }
        $cmds.Add(@{
            id = $script:CmdIds[$c]; name = $name; first = (ConvertTo-LucyVal $first); inv = $c.InvocationOperator.ToString()
            escaped = $escaped; t = $c.Extent.Text; parent = (Get-LucyParentCommand $c); pipe = $pipeId; pos = $pos
            top = (Test-LucyTopLevel $c)
            resolved = $resolved; els = $els; bound = $bound; bind_error = $bindErr; redir = (Get-LucyRedirections $c)
        })
    }

    $calls = [System.Collections.Generic.List[object]]::new()
    foreach ($m in $callAsts) {
        $member = $null
        if ($m.Member -is [StringConstantExpressionAst]) { $member = $m.Member.Value }
        $args2 = [System.Collections.Generic.List[object]]::new()
        if ($null -ne $m.Arguments) { foreach ($x in $m.Arguments) { $args2.Add((ConvertTo-LucyVal $x)) } }
        $tname = $null
        if ($m.Static -and $m.Expression -is [TypeExpressionAst]) { $tname = $m.Expression.TypeName.FullName }
        $calls.Add(@{ id = $script:CallIds[$m]; static = $m.Static; type = $tname; member = $member
                      recv = (ConvertTo-LucyVal $m.Expression); args = $args2; t = $m.Extent.Text
                      parent = (Get-LucyParentCommand $m) })
    }

    $assigns = [System.Collections.Generic.List[object]]::new()
    foreach ($a in $ast.FindAll({ param($n) $n -is [AssignmentStatementAst] }, $true)) {
        $var = $null
        if ($a.Left -is [VariableExpressionAst]) { $var = $a.Left.VariablePath.UserPath }
        elseif ($a.Left -is [ConvertExpressionAst] -and $a.Left.Child -is [VariableExpressionAst]) { $var = $a.Left.Child.VariablePath.UserPath }
        $val = $null; $pid2 = -1
        $r = $a.Right
        if ($r -is [CommandExpressionAst]) { $val = ConvertTo-LucyVal $r.Expression }
        elseif ($r -is [PipelineAst]) {
            if ($r.PipelineElements.Count -eq 1 -and $r.PipelineElements[0] -is [CommandExpressionAst]) {
                $val = ConvertTo-LucyVal $r.PipelineElements[0].Expression
            }
            else { $pid2 = Get-LucyId $pipeIds $r }
        }
        $assigns.Add(@{ var = $var; op = $a.Operator.ToString(); val = $val; pipe = $pid2; t = $a.Extent.Text
                        left = $a.Left.Extent.Text })
    }

    $funcs = [System.Collections.Generic.List[object]]::new()
    foreach ($f in $ast.FindAll({ param($n) $n -is [FunctionDefinitionAst] }, $true)) { $funcs.Add($f.Name) }

    return @{ ok = $true; errors = $errs; commands = $cmds; calls = $calls; pipes = $pipes; assigns = $assigns; functions = $funcs }
}

function ConvertTo-LucyAscii([string]$s) {
    return [regex]::Replace($s, '[^\x00-\x7F]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
}

function Write-LucyLine($obj) {
    $json = ConvertTo-Json -InputObject $obj -Depth 60 -Compress
    [Console]::Out.WriteLine((ConvertTo-LucyAscii $json))
    [Console]::Out.Flush()
}

Write-LucyLine @{ ready = $true; ps = $PSVersionTable.PSVersion.ToString() }
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    if ($line.Trim().Length -eq 0) { continue }
    $rid = $null
    try {
        $req = ConvertFrom-Json -InputObject $line
        $rid = $req.id
        if ($req.op -eq 'parse') {
            $resp = Invoke-LucyParse ([string]$req.command)
            $resp['id'] = $rid
        }
        else { $resp = @{ id = $rid; ok = $false; error = 'bilinmeyen op' } }
    }
    catch {
        $resp = @{ id = $rid; ok = $false; error = ($_.Exception.GetType().Name + ': ' + $_.Exception.Message) }
    }
    try { Write-LucyLine $resp }
    catch { Write-LucyLine @{ id = $rid; ok = $false; error = 'json: ' + $_.Exception.Message } }
}
