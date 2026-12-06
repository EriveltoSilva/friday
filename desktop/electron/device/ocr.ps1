# Finds text on a window with the OCR built into Windows (Windows.Media.Ocr), for the
# controls UI Automation can't see (helper.cs, click_text). Prints one JSON line:
#   {"ok":true,"matches":[[x,y,w,h],...]}   screen pixels of each place the text is
# Usage: ocr.ps1 -Hwnd <id> -Text <words>
param([Int64]$Hwnd, [string]$Text)
$ErrorActionPreference = "Stop"
try {
  Add-Type -AssemblyName System.Drawing
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  Add-Type @"
using System; using System.Runtime.InteropServices;
public static class OcrWin {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
  [void][OcrWin]::SetProcessDPIAware()
  $r = New-Object OcrWin+RECT
  [void][OcrWin]::GetWindowRect([IntPtr]$Hwnd, [ref]$r)
  $w = $r.R - $r.L; $h = $r.B - $r.T
  if ($w -le 0 -or $h -le 0) { throw "janela sem tamanho" }
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size)
  $file = [System.IO.Path]::Combine([System.IO.Path]::GetTempPath(), "baio-ocr-" + [guid]::NewGuid() + ".png")
  $bmp.Save($file, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()

  $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
  } | Select-Object -First 1
  function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(); $task.Result }

  [void][Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
  [void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
  [void][Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime]
  $sf = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($file)) ([Windows.Storage.StorageFile])
  $stream = Await ($sf.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $soft = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  $result = Await ($engine.RecognizeAsync($soft)) ([Windows.Media.Ocr.OcrResult])
  $stream.Dispose(); Remove-Item $file -ErrorAction SilentlyContinue

  $want = ($Text.ToLowerInvariant() -split '\s+') | Where-Object { $_ }
  $matches = @()
  foreach ($line in $result.Lines) {
    $words = @($line.Words)
    for ($i = 0; $i -le $words.Count - $want.Count; $i++) {
      $ok = $true
      for ($j = 0; $j -lt $want.Count; $j++) {
        if ($words[$i + $j].Text.ToLowerInvariant().Trim('.,:;!?') -ne $want[$j].Trim('.,:;!?')) { $ok = $false; break }
      }
      if (-not $ok) { continue }
      $first = $words[$i].BoundingRect; $last = $words[$i + $want.Count - 1].BoundingRect
      $x = [int]($r.L + $first.X); $y = [int]($r.T + [Math]::Min($first.Y, $last.Y))
      $matches += , @($x, $y, [int]($last.X + $last.Width - $first.X), [int][Math]::Max($first.Height, $last.Height))
    }
  }
  @{ ok = $true; matches = $matches } | ConvertTo-Json -Compress -Depth 4
} catch {
  @{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
}
