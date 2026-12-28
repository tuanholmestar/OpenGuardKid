$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$outPath = Join-Path $PSScriptRoot "freelance-radar.ico"
$faviconPath = Join-Path (Split-Path $PSScriptRoot -Parent) "public\favicon.ico"

function New-LogoBitmap([int]$size) {
  $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
  $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
  $g.Clear([System.Drawing.Color]::Transparent)

  [int]$pad = [Math]::Max(1, [int]($size * 0.04))
  [int]$rectSize = $size - ($pad * 2)
  [int]$radius = [Math]::Max(4, [int]($rectSize * 0.24))

  $path = New-Object System.Drawing.Drawing2D.GraphicsPath
  [int]$d = $radius * 2
  $path.AddArc($pad, $pad, $d, $d, 180, 90)
  $path.AddArc($pad + $rectSize - $d, $pad, $d, $d, 270, 90)
  $path.AddArc($pad + $rectSize - $d, $pad + $rectSize - $d, $d, $d, 0, 90)
  $path.AddArc($pad, $pad + $rectSize - $d, $d, $d, 90, 90)
  $path.CloseFigure()

  $pt1 = New-Object System.Drawing.Point($pad, $pad)
  $pt2 = New-Object System.Drawing.Point(($pad + $rectSize), ($pad + $rectSize))
  $c1 = [System.Drawing.Color]::FromArgb(255, 79, 124, 255)
  $c2 = [System.Drawing.Color]::FromArgb(255, 124, 58, 237)
  $grad = New-Object System.Drawing.Drawing2D.LinearGradientBrush($pt1, $pt2, $c1, $c2)
  $g.FillPath($grad, $path)

  # Subtle radar ring accent in top-right
  [float]$penW = [Math]::Max(1.0, [float]($size * 0.035))
  $ringPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(125, 255, 255, 255), $penW)
  [int]$ringSize = [int]($rectSize * 0.34)
  [int]$ringX = $pad + $rectSize - $ringSize - [int]($size * 0.1)
  [int]$ringY = $pad + [int]($size * 0.1)
  $g.DrawEllipse($ringPen, $ringX, $ringY, $ringSize, $ringSize)

  # Crisp bold "FR" text centered
  [float]$fontSize = [float]($size * 0.39)
  $font = New-Object System.Drawing.Font("Segoe UI", $fontSize, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
  $sf = New-Object System.Drawing.StringFormat
  $sf.Alignment = [System.Drawing.StringAlignment]::Center
  $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
  [float]$rx = [float]$pad
  [float]$ry = [float]($pad + ($size * 0.02))
  [float]$rw = [float]$rectSize
  [float]$rh = [float]$rectSize
  $textRect = New-Object System.Drawing.RectangleF($rx, $ry, $rw, $rh)
  $g.DrawString("FR", $font, [System.Drawing.Brushes]::White, $textRect, $sf)

  $font.Dispose()
  $ringPen.Dispose()
  $grad.Dispose()
  $path.Dispose()
  $g.Dispose()
  return $bmp
}

$sizes = @(32, 48, 64, 256)
$pngStreams = @()

foreach ($s in $sizes) {
  $bmp = New-LogoBitmap $s
  $ms = New-Object System.IO.MemoryStream
  $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
  $pngStreams += ,($ms.ToArray())
  $ms.Dispose()
  $bmp.Dispose()
}

$fs = [System.IO.File]::Open($outPath, [System.IO.FileMode]::Create)
$bw = New-Object System.IO.BinaryWriter($fs)

$bw.Write([uint16]0)
$bw.Write([uint16]1)
$bw.Write([uint16]$sizes.Count)

$offset = 6 + (16 * $sizes.Count)
for ($i = 0; $i -lt $sizes.Count; $i++) {
  $s = $sizes[$i]
  $bytes = $pngStreams[$i]
  $dim = if ($s -ge 256) { [byte]0 } else { [byte]$s }
  $bw.Write($dim)
  $bw.Write($dim)
  $bw.Write([byte]0)
  $bw.Write([byte]0)
  $bw.Write([uint16]1)
  $bw.Write([uint16]32)
  $bw.Write([uint32]$bytes.Length)
  $bw.Write([uint32]$offset)
  $offset += $bytes.Length
}

foreach ($bytes in $pngStreams) {
  $bw.Write($bytes)
}

$bw.Close()
$fs.Close()

Copy-Item -Path $outPath -Destination $faviconPath -Force
Write-Output ("Generated icon cleanly (" + (Get-Item $outPath).Length + " bytes)")
