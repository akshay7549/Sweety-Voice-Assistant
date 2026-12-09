$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$p=[Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($operation,[Type]$type) { $task=$method.MakeGenericMethod($type).Invoke($null,@($operation));$task.GetAwaiter().GetResult() }
$file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync([string]$p.path)) ([Windows.Storage.StorageFile])
$stream=Await ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
try {
    $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if(-not $engine){throw 'No installed Windows OCR language. Add an OCR-capable language in Windows Settings.'}
        $result=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lines=@()
        foreach($line in $result.Lines){
            $words=@()
            foreach($word in $line.Words){$b=$word.BoundingRect;$words+=@{text=$word.Text;x=$b.X;y=$b.Y;width=$b.Width;height=$b.Height}}
            $lines+=@{text=$line.Text;words=$words}
        }
        @{text=$result.Text;language=$engine.RecognizerLanguage.LanguageTag;lines=$lines}|ConvertTo-Json -Depth 8 -Compress
    } finally {$bitmap.Dispose()}
} finally {$stream.Dispose()}
