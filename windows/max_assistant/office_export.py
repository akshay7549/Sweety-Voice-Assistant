"""Export an Office document to a separate, verified PDF in the workspace."""
import os
from pathlib import Path
import tempfile

from . import file_tools, system_tools


APPLICATIONS = {
    '.docx': ('Word.Application', 'WINWORD', 'Documents',
              '$items.Open($p.source, $false, $true, $false)',
              '$document.ExportAsFixedFormat($p.dest, 17)', '$document.Close(0)'),
    '.xlsx': ('Excel.Application', 'EXCEL', 'Workbooks',
              '$items.Open($p.source, 0, $true)',
              '$document.ExportAsFixedFormat(0, $p.dest)', '$document.Close($false)'),
    '.pptx': ('PowerPoint.Application', 'POWERPNT', 'Presentations',
              '$items.Open($p.source, -1, 0, 0)',
              '$document.SaveAs($p.dest, 32)', '$document.Close()'),
}


def export_pdf(root, source, destination, *, cancelled=lambda: False):
    source = file_tools.inside(root, source)
    destination = file_tools.inside(root, destination, must_exist=False)
    if not source.is_file() or source.suffix.lower() not in APPLICATIONS:
        raise ValueError('Choose a .docx, .xlsx, or .pptx file.')
    if destination.suffix.lower() != '.pdf' or destination.exists() or not destination.parent.is_dir():
        raise ValueError('Choose a new .pdf path in an existing workspace folder.')
    if cancelled():
        raise RuntimeError('PDF conversion stopped.')

    prog_id, process_name, collection, open_document, export_document, close_document = APPLICATIONS[source.suffix.lower()]
    script = f'''
        if (-not [type]::GetTypeFromProgID('{prog_id}', $false)) {{
            throw '{prog_id} is not installed.'
        }}
        $wasRunning = [bool](Get-Process -Name '{process_name}' -ErrorAction SilentlyContinue)
        $app = New-Object -ComObject '{prog_id}'
        $items = $app.{collection}
        try {{
            foreach ($openItem in $items) {{
                if ($openItem.FullName -eq $p.source) {{
                    throw 'Close this source document in Office before exporting it.'
                }}
            }}
            $previousSecurity = $app.AutomationSecurity
            $document = $null
            try {{
                try {{
                    $app.AutomationSecurity = 3
                    $document = {open_document}
                }} finally {{
                    $app.AutomationSecurity = $previousSecurity
                }}
                {export_document}
            }} finally {{
                if ($null -ne $document) {{ {close_document} }}
            }}
        }} finally {{
            if (-not $wasRunning -and $items.Count -eq 0) {{ $app.Quit() }}
        }}
    '''
    with tempfile.TemporaryDirectory(prefix='.sweety-pdf-', dir=destination.parent) as scratch:
        staged = Path(scratch) / 'export.pdf'
        system_tools.ps(script, {'source': str(source), 'dest': str(staged)}, 120)
        if cancelled():
            raise RuntimeError('PDF conversion stopped before saving the output.')
        from pypdf import PdfReader

        with staged.open('rb') as stream:
            pages = len(PdfReader(stream).pages)
        if not pages:
            raise RuntimeError('Office returned an empty PDF.')
        if cancelled():
            raise RuntimeError('PDF conversion stopped before saving the output.')
        file_tools.inside(root, destination, must_exist=False)
        if destination.exists():
            raise FileExistsError('PDF output already exists.')
        # Windows rename fails if another process creates the destination first.
        os.rename(staged, destination)
    return {'pdf': str(destination), 'pages': pages}
