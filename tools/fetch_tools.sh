set -e
cd "C:/Users/firas/Desktop/vid/tools"
echo "== Rhubarb"
curl -sSL -o rhubarb.zip https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/Rhubarb-Lip-Sync-1.14.0-Windows.zip
mkdir -p rhubarb_dl && unzip -q -o rhubarb.zip -d rhubarb_dl && rm rhubarb.zip
echo "== Blender 5.2.5"
curl -sSL -o blender.zip https://download.blender.org/release/Blender5.2/blender-5.2.5-windows-x64.zip
mkdir -p blender_dl && unzip -q -o blender.zip -d blender_dl && rm blender.zip
echo "== DONE"
ls rhubarb_dl blender_dl
