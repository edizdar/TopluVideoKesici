"""
Masaüstü kısayolu oluşturma betiği
"""
import os
import subprocess


def create_desktop_shortcut():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    desktop = os.path.join(os.environ.get("USERPROFILE", "C:\\"), "Desktop")
    shortcut_path = os.path.join(desktop, "Toplu Video Kesici.lnk")

    exe_path = os.path.join(script_dir, "dist", "TopluVideoKesici.exe")
    icon_path = os.path.join(script_dir, "assets", "icon.ico")

    if os.path.isfile(exe_path):
        target_path = exe_path
        arguments = ""
        working_dir = os.path.dirname(exe_path)
    else:
        target_path = "wscript.exe"
        arguments = f'"{os.path.join(script_dir, "Baslat.vbs")}"'
        working_dir = script_dir

    icon_stmt = f'$Shortcut.IconLocation = "{icon_path},0"' if os.path.isfile(icon_path) else ""

    ps_code = f"""
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
$Shortcut.TargetPath = "{target_path}"
$Shortcut.Arguments = '{arguments}'
$Shortcut.WorkingDirectory = "{working_dir}"
$Shortcut.Description = "Toplu Video Kesici - Kayipsiz Video Kesim"
{icon_stmt}
$Shortcut.Save()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_code], check=True)
    print("Masaustu kisayolu basariyla olusturuldu.")


if __name__ == "__main__":
    create_desktop_shortcut()
