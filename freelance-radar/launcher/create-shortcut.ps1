$ErrorActionPreference = 'Stop'

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

[ComImport]
[Guid("00021401-0000-0000-C000-000000000046")]
public class ShellLink {}

[ComImport]
[InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
[Guid("000214F9-0000-0000-C000-000000000046")]
public interface IShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cchMaxPath, IntPtr pfd, int fFlags);
    void GetIDList(out IntPtr ppidl);
    void SetIDList(IntPtr pidl);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cchMaxName);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cchMaxPath);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cchMaxPath);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
    void GetHotkey(out short pwHotkey);
    void SetHotkey(short wHotkey);
    void GetShowCmd(out int piShowCmd);
    void SetShowCmd(int iShowCmd);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cchIconPath, out int piIcon);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, int dwReserved);
    void Resolve(IntPtr hwnd, int fFlags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
}

public static class ShortcutHelper {
    public static void Create(string lnkPath, string target, string args, string workDir, string iconPath, string desc, int showCmd) {
        IShellLinkW link = (IShellLinkW)new ShellLink();
        link.SetPath(target);
        link.SetArguments(args);
        link.SetWorkingDirectory(workDir);
        link.SetIconLocation(iconPath, 0);
        link.SetDescription(desc);
        link.SetShowCmd(showCmd);
        ((IPersistFile)link).Save(lnkPath, false);
    }
}
"@

$desktop = [Environment]::GetFolderPath('Desktop')
if (-not $desktop -or -not (Test-Path $desktop)) {
  throw "Could not resolve Desktop path: '$desktop'"
}

$appDir = Split-Path $PSScriptRoot -Parent
$psScript = Join-Path $PSScriptRoot 'launch.ps1'
$iconPath = Join-Path $PSScriptRoot 'freelance-radar.ico'
$shortcutPath = Join-Path $desktop 'Freelance Radar.lnk'
$targetExe = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$psScript`""

[ShortcutHelper]::Create(
  $shortcutPath,
  $targetExe,
  $args,
  $appDir,
  $iconPath,
  'Launch Freelance Radar (Live Jobs, Scam Detector & Student Roadmap)',
  7
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Write-Output "SHORTCUT_CREATED: $shortcutPath"
Write-Output "PS_EXISTS: $(Test-Path $psScript) -> $psScript"
Write-Output "ICO_EXISTS: $(Test-Path $iconPath) -> $iconPath"
