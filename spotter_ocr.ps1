$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1

function Wait-Result($Operation, [Type]$ResultType) {
    $task = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.GetAwaiter().GetResult()
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { throw 'Install a Windows OCR language for the fuel display.' }
$memory = [System.IO.MemoryStream]::new([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
try {
    $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    if ($decoder.PixelWidth -gt 1600 -or $decoder.PixelHeight -gt 1024) { throw 'Select only the fuel widget.' }
    $bitmap = Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        $result = Wait-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lines = @(foreach ($line in $result.Lines) {
            $rects = @($line.Words | ForEach-Object { $_.BoundingRect })
            $first = $rects[0]
            $last = $rects[-1]
            # The tank fraction can end in 96.O or split into "96." and "O L".
            $text = $line.Text -replace '(?<=\d[.,])o(?=[\d\s/]|$)', '0' -replace '^o(?=\s+(?:gal|l)\b)', '0'
            @{
                text = $text
                words = @(
                    foreach ($word in $line.Words) {
                        $rect = $word.BoundingRect
                        @{ text = $word.Text; left = $rect.X; right = $rect.X + $rect.Width }
                    }
                )
                left = $first.X
                right = $last.X + $last.Width
                y = $first.Y + $first.Height / 2
                height = $first.Height
            }
        })
        ConvertTo-Json -InputObject $lines -Depth 5 -Compress
    } finally { $bitmap.Dispose() }
} finally {
    $stream.Dispose()
    $memory.Dispose()
}
