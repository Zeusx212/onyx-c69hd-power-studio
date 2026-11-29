"""
Flashable Magisk Module Generator for Onyx Boox C69HD Button Remapper (with On-Device WebUI GUI).
Produces a Magisk & TWRP flashable ZIP containing:
- META-INF/com/google/android/update-binary & updater-script
- module.prop, customize.sh, service.sh, action.sh
- system/usr/keylayout/gpio-keys.kl (preconfigured with user's chosen mappings)
- webroot/index.html & webroot/cgi-bin/api.sh (on-device E-Ink WebUI via busybox httpd)
"""

import os
import sys
import zipfile


MODULE_ID = "c69hd-button-remapper"
MODULE_NAME = "Onyx Boox C69HD Button Remapper Studio"
MODULE_VERSION = "v1.0.0"
MODULE_VERSION_CODE = "100"


def _find_magisk_update_binary():
    """Extracts the verified Magisk update-binary from assets/c69hd-wake.zip."""
    search_bases = [
        getattr(sys, "_MEIPASS", None),
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        os.getcwd(),
    ]
    for base in search_bases:
        if not base:
            continue
        wake_zip = os.path.join(base, "assets", "c69hd-wake.zip")
        if os.path.isfile(wake_zip):
            with zipfile.ZipFile(wake_zip, "r") as zf:
                return zf.read("META-INF/com/google/android/update-binary")
    raise FileNotFoundError("Could not locate assets/c69hd-wake.zip to extract Magisk update-binary.")


def generate_kl_content(top_key="PAGE_UP", bottom_key="PAGE_DOWN"):
    """Generates compliant gpio-keys.kl with WAKE flag for power/sleep/wakeup keys."""
    def _fmt(scancode, keycode):
        kc = (keycode or "PAGE_UP").strip().upper()
        if kc in ("POWER", "SLEEP", "WAKEUP"):
            return f"key {scancode:<5} {kc} WAKE\n"
        return f"key {scancode:<5} {kc}\n"

    return (
        "# Onyx Boox C69HD Remapped Keylayout (c69hd-button-remapper)\n"
        "key 115   VOLUME_UP\n"
        "key 114   VOLUME_DOWN\n"
        "key 102   HOME\n"
        "key 528   FOCUS\n"
        "key 766   CAMERA\n"
        + _fmt(104, top_key)
        + _fmt(109, bottom_key)
    )


def _build_customize_sh():
    return """#!/system/bin/sh
ui_print "***********************************************"
ui_print "  Onyx Boox C69HD Button Remapper Studio"
ui_print "  Systemless Keylayout + On-Device WebUI GUI"
ui_print "***********************************************"
ui_print "- Setting module permissions..."
set_perm_recursive "$MODPATH" 0 0 0755 0644
set_perm "$MODPATH/action.sh" 0 0 0755
set_perm "$MODPATH/service.sh" 0 0 0755
set_perm "$MODPATH/webroot/cgi-bin/api.sh" 0 0 0755
ui_print "- Applying settings immediately if booted..."
if [ "$(getprop sys.boot_completed)" = "1" ]; then
    mount -o bind "$MODPATH/system/usr/keylayout/gpio-keys.kl" /system/usr/keylayout/gpio-keys.kl 2>/dev/null || true
    am broadcast -a onyx.action.refresh_keymapping >/dev/null 2>&1 || true
fi
ui_print "- Done! Tap 'Action' in Magisk Manager to open the GUI."
"""


def _build_service_sh():
    return """#!/system/bin/sh
MODDIR=${0%/*}

while [ "$(getprop sys.boot_completed)" != "1" ]; do
    sleep 2
done

# Ensure bind mount is active
if [ -f "$MODDIR/system/usr/keylayout/gpio-keys.kl" ]; then
    mount -o bind "$MODDIR/system/usr/keylayout/gpio-keys.kl" /system/usr/keylayout/gpio-keys.kl 2>/dev/null || true
fi

# Re-apply Onyx settings from config.env
if [ -f "$MODDIR/config.env" ]; then
    . "$MODDIR/config.env"
    if [ -n "$TOP_LONG" ] && [ -n "$BOTTOM_LONG" ]; then
        if [ "$TOP_LONG" != "none" ] || [ "$BOTTOM_LONG" != "none" ]; then
            settings put global key_custom_side_key_long_press_enable 1
            settings put global key_custom_side_key_long_press_up "$TOP_LONG"
            settings put global key_custom_side_key_long_press_down "$BOTTOM_LONG"
        else
            settings put global key_custom_side_key_long_press_enable 0
            settings put global key_custom_side_key_long_press_up "none"
            settings put global key_custom_side_key_long_press_down "none"
        fi
    fi
    if [ -n "$CENTER_LONG" ]; then
        if [ -n "$CENTER_SHORT" ]; then
            settings put global key_custom_side_key_short_press_enable 1
            settings put global KEYCODE_BACK "{\\"longPressAction\\":\\"$CENTER_LONG\\",\\"shortPressAction\\":\\"$CENTER_SHORT\\"}"
        else
            settings put global key_custom_side_key_short_press_enable 0
            settings put global KEYCODE_BACK "{\\"longPressAction\\":\\"$CENTER_LONG\\"}"
        fi
    fi
    am broadcast -a onyx.action.refresh_keymapping >/dev/null 2>&1 || true
fi
"""


def _build_action_sh():
    return """#!/system/bin/sh
MODDIR=${0%/*}
PORT=8765

BUSYBOX="/data/adb/magisk/busybox"
if [ ! -x "$BUSYBOX" ]; then
    BUSYBOX="$(command -v busybox 2>/dev/null)"
fi

if [ ! -x "$BUSYBOX" ]; then
    echo "! Error: Magisk busybox not found."
    exit 1
fi

chmod 755 "$MODDIR/webroot/cgi-bin/api.sh" 2>/dev/null

# Restart httpd cleanly on loopback
pkill -f "httpd -p 127.0.0.1:$PORT" 2>/dev/null || true
sleep 0.2
"$BUSYBOX" httpd -p "127.0.0.1:$PORT" -h "$MODDIR/webroot"

echo "- Button Remapper GUI running at http://127.0.0.1:$PORT/"
echo "- Opening browser on device..."
am start -a android.intent.action.VIEW -d "http://127.0.0.1:$PORT/" >/dev/null 2>&1
"""


def _build_api_sh():
    return """#!/system/bin/sh
MODDIR="$(cd "${0%/*}/../.." && pwd)"
KL_FILE="$MODDIR/system/usr/keylayout/gpio-keys.kl"
CFG_FILE="$MODDIR/config.env"

echo "Content-Type: application/json"
echo "Cache-Control: no-store"
echo ""

urldecode() {
    printf '%b' "${1//%/\\\\x}"
}

get_param() {
    echo "$QUERY_STRING" | tr '&' '\\n' | while IFS='=' read -r k v; do
        if [ "$k" = "$1" ]; then
            urldecode "${v//+/ }"
            return
        fi
    done
}

ACTION="$(get_param action)"
[ -z "$ACTION" ] && ACTION="get"

if [ "$ACTION" = "get" ]; then
    TOP_KEY="PAGE_UP"
    BOTTOM_KEY="PAGE_DOWN"
    SRC_KL="/system/usr/keylayout/gpio-keys.kl"
    [ -f "$KL_FILE" ] && SRC_KL="$KL_FILE"
    if [ -f "$SRC_KL" ]; then
        T=$(awk '$1=="key" && $2=="104" {print $3; exit}' "$SRC_KL")
        B=$(awk '$1=="key" && $2=="109" {print $3; exit}' "$SRC_KL")
        [ -n "$T" ] && TOP_KEY="$T"
        [ -n "$B" ] && BOTTOM_KEY="$B"
    fi
    TOP_LONG=$(settings get global key_custom_side_key_long_press_up 2>/dev/null)
    BOT_LONG=$(settings get global key_custom_side_key_long_press_down 2>/dev/null)
    [ "$TOP_LONG" = "null" ] || [ -z "$TOP_LONG" ] && TOP_LONG="none"
    [ "$BOT_LONG" = "null" ] || [ -z "$BOT_LONG" ] && BOT_LONG="none"
    BACK_JSON=$(settings get global KEYCODE_BACK 2>/dev/null)
    CENTER_LONG=$(echo "$BACK_JSON" | sed -n 's/.*"longPressAction":"\\([^"]*\\)".*/\\1/p')
    CENTER_SHORT=$(echo "$BACK_JSON" | sed -n 's/.*"shortPressAction":"\\([^"]*\\)".*/\\1/p')
    [ -z "$CENTER_LONG" ] && CENTER_LONG="toggleFrontLight"
    printf '{"ok":true,"top_key":"%s","bottom_key":"%s","top_long":"%s","bottom_long":"%s","center_short":"%s","center_long":"%s"}\\n' \\
        "$TOP_KEY" "$BOTTOM_KEY" "$TOP_LONG" "$BOT_LONG" "$CENTER_SHORT" "$CENTER_LONG"
    exit 0
fi

if [ "$ACTION" = "apply" ]; then
    TOP_KEY="$(get_param top)"
    BOTTOM_KEY="$(get_param bottom)"
    TOP_LONG="$(get_param top_long)"
    BOTTOM_LONG="$(get_param bottom_long)"
    CENTER_SHORT="$(get_param center_short)"
    CENTER_LONG="$(get_param center_long)"

    [ -z "$TOP_KEY" ] && TOP_KEY="PAGE_UP"
    [ -z "$BOTTOM_KEY" ] && BOTTOM_KEY="PAGE_DOWN"
    [ -z "$TOP_LONG" ] && TOP_LONG="none"
    [ -z "$BOTTOM_LONG" ] && BOTTOM_LONG="none"
    [ -z "$CENTER_LONG" ] && CENTER_LONG="toggleFrontLight"

    mkdir -p "$MODDIR/system/usr/keylayout"
    {
        echo "# Onyx Boox C69HD Remapped Keylayout (c69hd-button-remapper)"
        echo "key 115   VOLUME_UP"
        echo "key 114   VOLUME_DOWN"
        echo "key 102   HOME"
        echo "key 528   FOCUS"
        echo "key 766   CAMERA"
        if [ "$TOP_KEY" = "POWER" ] || [ "$TOP_KEY" = "SLEEP" ] || [ "$TOP_KEY" = "WAKEUP" ]; then
            echo "key 104   $TOP_KEY WAKE"
        else
            echo "key 104   $TOP_KEY"
        fi
        if [ "$BOTTOM_KEY" = "POWER" ] || [ "$BOTTOM_KEY" = "SLEEP" ] || [ "$BOTTOM_KEY" = "WAKEUP" ]; then
            echo "key 109   $BOTTOM_KEY WAKE"
        else
            echo "key 109   $BOTTOM_KEY"
        fi
    } > "$KL_FILE"
    chmod 644 "$KL_FILE"

    {
        echo "TOP_KEY='$TOP_KEY'"
        echo "BOTTOM_KEY='$BOTTOM_KEY'"
        echo "TOP_LONG='$TOP_LONG'"
        echo "BOTTOM_LONG='$BOTTOM_LONG'"
        echo "CENTER_SHORT='$CENTER_SHORT'"
        echo "CENTER_LONG='$CENTER_LONG'"
    } > "$CFG_FILE"

    umount /system/usr/keylayout/gpio-keys.kl 2>/dev/null || true
    mount -o bind "$KL_FILE" /system/usr/keylayout/gpio-keys.kl 2>/dev/null || true

    if [ "$TOP_LONG" != "none" ] || [ "$BOTTOM_LONG" != "none" ]; then
        settings put global key_custom_side_key_long_press_enable 1
        settings put global key_custom_side_key_long_press_up "$TOP_LONG"
        settings put global key_custom_side_key_long_press_down "$BOTTOM_LONG"
    else
        settings put global key_custom_side_key_long_press_enable 0
        settings put global key_custom_side_key_long_press_up "none"
        settings put global key_custom_side_key_long_press_down "none"
    fi

    if [ -n "$CENTER_SHORT" ]; then
        settings put global key_custom_side_key_short_press_enable 1
        settings put global KEYCODE_BACK "{\\"longPressAction\\":\\"$CENTER_LONG\\",\\"shortPressAction\\":\\"$CENTER_SHORT\\"}"
    else
        settings put global key_custom_side_key_short_press_enable 0
        settings put global KEYCODE_BACK "{\\"longPressAction\\":\\"$CENTER_LONG\\"}"
    fi

    am broadcast -a onyx.action.refresh_keymapping >/dev/null 2>&1 || true
    printf '{"ok":true,"message":"Applied! Top=%s, Bottom=%s (Active immediately & saved across reboots)."}\\n' "$TOP_KEY" "$BOTTOM_KEY"
    exit 0
fi

if [ "$ACTION" = "reset" ]; then
    umount /system/usr/keylayout/gpio-keys.kl 2>/dev/null || true
    rm -f "$KL_FILE" "$CFG_FILE"
    settings put global key_custom_side_key_long_press_enable 0
    settings put global key_custom_side_key_long_press_up "none"
    settings put global key_custom_side_key_long_press_down "none"
    settings put global key_custom_side_key_short_press_enable 0
    settings put global KEYCODE_BACK '{"longPressAction":"toggleFrontLight"}'
    am broadcast -a onyx.action.refresh_keymapping >/dev/null 2>&1 || true
    printf '{"ok":true,"message":"Reset to Onyx C69HD factory defaults (PAGE_UP / PAGE_DOWN)."}\\n'
    exit 0
fi

printf '{"ok":false,"message":"Unknown action"}\\n'
"""


def _build_webroot_html():
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<title>C69HD Button Remapper</title>
<style>
  * { box-sizing: border-box; font-family: sans-serif; }
  body { margin: 0; padding: 14px; background: #ffffff; color: #000000; }
  h1 { font-size: 20px; margin: 0 0 4px 0; border-bottom: 3px solid #000; padding-bottom: 6px; }
  .sub { font-size: 13px; color: #333; margin-bottom: 14px; }
  .card { border: 2px solid #000; border-radius: 6px; padding: 12px; margin-bottom: 14px; background: #fff; }
  .card h2 { font-size: 16px; margin: 0 0 8px 0; }
  label { display: block; font-size: 13px; font-weight: bold; margin: 8px 0 4px 0; }
  select { width: 100%; padding: 10px; font-size: 15px; border: 2px solid #000; background: #fff; color: #000; border-radius: 4px; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
  button { flex: 1; min-width: 140px; padding: 12px; font-size: 15px; font-weight: bold; border: 2px solid #000; border-radius: 4px; cursor: pointer; background: #fff; color: #000; }
  button.primary { background: #000; color: #fff; }
  button.preset { font-size: 13px; padding: 9px; min-width: 46%; }
  #status { border: 2px solid #000; padding: 10px; margin-bottom: 12px; font-weight: bold; font-size: 14px; background: #f2f2f2; }
</style>
</head>
<body>
  <h1>Onyx C69HD Button Remapper</h1>
  <div class="sub">Systemless Magisk Module • Instant Live Apply</div>

  <div id="status">Loading current button mappings...</div>

  <div class="card">
    <h2>Quick Presets</h2>
    <div class="btn-row">
      <button class="preset" onclick="setPreset('PAGE_UP','PAGE_DOWN')">Page Turn (Default)</button>
      <button class="preset" onclick="setPreset('VOLUME_UP','VOLUME_DOWN')">Volume Keys (Kindle)</button>
      <button class="preset" onclick="setPreset('POWER','PAGE_DOWN')">Top=Power, Bot=Next</button>
      <button class="preset" onclick="setPreset('PAGE_UP','POWER')">Top=Prev, Bot=Power</button>
      <button class="preset" onclick="setPreset('POWER','SLEEP')">Dual Power / Sleep</button>
      <button class="preset" onclick="setPreset('PAGE_DOWN','PAGE_UP')">Inverted Page Turn</button>
      <button class="preset" onclick="setPreset('DPAD_UP','DPAD_DOWN')">D-Pad Scroll</button>
      <button class="preset" onclick="setPreset('HOME','BACK')">Home + Back</button>
    </div>
  </div>

  <div class="card">
    <h2>Physical Side Buttons (gpio-keys)</h2>
    <label for="top_key">Top Side Button (Key 104)</label>
    <select id="top_key"></select>

    <label for="bottom_key">Bottom Side Button (Key 109)</label>
    <select id="bottom_key"></select>

    <label for="top_long">Top Long-Press Action</label>
    <select id="top_long"></select>

    <label for="bottom_long">Bottom Long-Press Action</label>
    <select id="bottom_long"></select>
  </div>

  <div class="card">
    <h2>Center Front Button (KEYCODE_BACK)</h2>
    <label for="center_short">Short Press Action</label>
    <select id="center_short"></select>

    <label for="center_long">Long Press Action</label>
    <select id="center_long"></select>
  </div>

  <div class="btn-row">
    <button class="primary" onclick="applyConfig()">Apply &amp; Save</button>
    <button onclick="resetConfig()">Reset Defaults</button>
  </div>

<script>
const KEYCODES = [
  ["PAGE_UP", "PAGE_UP (Previous Page)"],
  ["PAGE_DOWN", "PAGE_DOWN (Next Page)"],
  ["POWER", "POWER (Sleep / Wake)"],
  ["SLEEP", "SLEEP (Standby)"],
  ["WAKEUP", "WAKEUP (Wake Screen)"],
  ["VOLUME_UP", "VOLUME_UP"],
  ["VOLUME_DOWN", "VOLUME_DOWN"],
  ["DPAD_UP", "DPAD_UP"],
  ["DPAD_DOWN", "DPAD_DOWN"],
  ["DPAD_LEFT", "DPAD_LEFT"],
  ["DPAD_RIGHT", "DPAD_RIGHT"],
  ["BACK", "BACK"],
  ["HOME", "HOME"],
  ["APP_SWITCH", "APP_SWITCH (Recents)"],
  ["MEDIA_PREVIOUS", "MEDIA_PREVIOUS"],
  ["MEDIA_NEXT", "MEDIA_NEXT"],
  ["ZOOM_IN", "ZOOM_IN"],
  ["ZOOM_OUT", "ZOOM_OUT"]
];

const LONG_ACTIONS = [
  ["none", "No Action (Standard Press)"],
  ["power", "Sleep / Power Off Screen"],
  ["fullRefreshScreen", "Full E-Ink Refresh"],
  ["screenshot", "Take Screenshot"],
  ["toggleA2", "Toggle A2 Mode"],
  ["showRefreshModeDialog", "Refresh Mode Dialog"],
  ["back_to_home", "Return to Home"],
  ["KEYCODE_APP_SWITCH", "Recent Apps"]
];

const CENTER_SHORT_ACTIONS = [
  ["", "Default Back"],
  ["back_to_home", "Home Screen"],
  ["power", "Sleep / Power Off"],
  ["fullRefreshScreen", "Full E-Ink Refresh"],
  ["screenshot", "Screenshot"],
  ["toggleFrontLight", "Toggle Frontlight"],
  ["KEYCODE_APP_SWITCH", "Recent Apps"]
];

const CENTER_LONG_ACTIONS = [
  ["toggleFrontLight", "Toggle Frontlight (Default)"],
  ["power", "Sleep / Power Off"],
  ["fullRefreshScreen", "Full E-Ink Refresh"],
  ["back_to_home", "Home Screen"],
  ["screenshot", "Screenshot"],
  ["KEYCODE_APP_SWITCH", "Recent Apps"],
  ["none", "Disabled"]
];

function fillSelect(id, opts) {
  const el = document.getElementById(id);
  el.innerHTML = "";
  opts.forEach(([val, label]) => {
    const o = document.createElement("option");
    o.value = val;
    o.textContent = label;
    el.appendChild(o);
  });
}

fillSelect("top_key", KEYCODES);
fillSelect("bottom_key", KEYCODES);
fillSelect("top_long", LONG_ACTIONS);
fillSelect("bottom_long", LONG_ACTIONS);
fillSelect("center_short", CENTER_SHORT_ACTIONS);
fillSelect("center_long", CENTER_LONG_ACTIONS);

function setStatus(msg) {
  document.getElementById("status").textContent = msg;
}

function setPreset(t, b) {
  document.getElementById("top_key").value = t;
  document.getElementById("bottom_key").value = b;
  setStatus("Preset selected: Top=" + t + ", Bottom=" + b + " — tap 'Apply & Save'!");
}

async function loadCurrent() {
  try {
    const r = await fetch("/cgi-bin/api.sh?action=get");
    const d = await r.json();
    if (d.ok) {
      document.getElementById("top_key").value = d.top_key || "PAGE_UP";
      document.getElementById("bottom_key").value = d.bottom_key || "PAGE_DOWN";
      document.getElementById("top_long").value = d.top_long || "none";
      document.getElementById("bottom_long").value = d.bottom_long || "none";
      document.getElementById("center_short").value = d.center_short || "";
      document.getElementById("center_long").value = d.center_long || "toggleFrontLight";
      setStatus("Active: Top=" + d.top_key + " | Bottom=" + d.bottom_key);
    }
  } catch (e) {
    setStatus("Ready (Could not auto-read live state; select and tap Apply).");
  }
}

async function applyConfig() {
  setStatus("Applying remapping...");
  const q = new URLSearchParams({
    action: "apply",
    top: document.getElementById("top_key").value,
    bottom: document.getElementById("bottom_key").value,
    top_long: document.getElementById("top_long").value,
    bottom_long: document.getElementById("bottom_long").value,
    center_short: document.getElementById("center_short").value,
    center_long: document.getElementById("center_long").value
  });
  try {
    const r = await fetch("/cgi-bin/api.sh?" + q.toString());
    const d = await r.json();
    setStatus(d.message || "Applied!");
  } catch (e) {
    setStatus("Error applying config: " + e);
  }
}

async function resetConfig() {
  setStatus("Resetting to factory defaults...");
  try {
    const r = await fetch("/cgi-bin/api.sh?action=reset");
    const d = await r.json();
    setStatus(d.message || "Reset complete!");
    loadCurrent();
  } catch (e) {
    setStatus("Error resetting: " + e);
  }
}

loadCurrent();
</script>
</body>
</html>
"""


def build_button_remapper_module_zip(
    output_zip_path,
    top_key="PAGE_UP",
    bottom_key="PAGE_DOWN",
    top_long="none",
    bottom_long="none",
    center_short="",
    center_long="toggleFrontLight",
):
    """
    Creates a flashable Magisk & TWRP module ZIP containing systemless gpio-keys.kl,
    persistent boot service, Magisk Action button launcher, and E-Ink WebUI GUI.
    """
    update_binary = _find_magisk_update_binary()
    os.makedirs(os.path.dirname(os.path.abspath(output_zip_path)), exist_ok=True)

    module_prop = (
        f"id={MODULE_ID}\n"
        f"name={MODULE_NAME}\n"
        f"version={MODULE_VERSION}\n"
        f"versionCode={MODULE_VERSION_CODE}\n"
        f"author=Zeusx212\n"
        f"description=Systemless side & front button remapper with on-device E-Ink WebUI GUI (tap Action in Magisk Manager to configure).\n"
    )

    config_env = (
        f"TOP_KEY='{top_key.strip().upper()}'\n"
        f"BOTTOM_KEY='{bottom_key.strip().upper()}'\n"
        f"TOP_LONG='{top_long}'\n"
        f"BOTTOM_LONG='{bottom_long}'\n"
        f"CENTER_SHORT='{center_short}'\n"
        f"CENTER_LONG='{center_long}'\n"
    )

    files = {
        "META-INF/com/google/android/update-binary": update_binary,
        "META-INF/com/google/android/updater-script": b"#MAGISK\n",
        "module.prop": module_prop.encode("utf-8"),
        "config.env": config_env.encode("utf-8"),
        "customize.sh": _build_customize_sh().replace("\r\n", "\n").encode("utf-8"),
        "service.sh": _build_service_sh().replace("\r\n", "\n").encode("utf-8"),
        "action.sh": _build_action_sh().replace("\r\n", "\n").encode("utf-8"),
        "system/usr/keylayout/gpio-keys.kl": generate_kl_content(top_key, bottom_key).replace("\r\n", "\n").encode("utf-8"),
        "webroot/index.html": _build_webroot_html().replace("\r\n", "\n").encode("utf-8"),
        "webroot/cgi-bin/api.sh": _build_api_sh().replace("\r\n", "\n").encode("utf-8"),
    }

    with zipfile.ZipFile(output_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, data in files.items():
            zi = zipfile.ZipInfo(arcname)
            zi.create_system = 3  # UNIX permissions
            if arcname.endswith(".sh") or arcname == "META-INF/com/google/android/update-binary":
                zi.external_attr = 0o755 << 16
            else:
                zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)

    return os.path.abspath(output_zip_path)
