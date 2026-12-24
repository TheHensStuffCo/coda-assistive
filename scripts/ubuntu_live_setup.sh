#!/usr/bin/env bash
# Prepare throwaway files, accessibility flags and portals for the Ubuntu live checks.
export XDG_RUNTIME_DIR=/run/user/1000
export WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
export DISPLAY=${DISPLAY:-:0}
export PATH=$PATH:/snap/bin
if [ -z "$DBUS_SESSION_BUS_ADDRESS" ] && [ -S /run/user/1000/bus ]; then
  export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
fi
mkdir -p "$HOME/.config/dconf"
gsettings set org.a11y.Status IsEnabled true 2>/dev/null || true
gsettings set org.a11y.Status ScreenReaderEnabled true 2>/dev/null || true
gsettings set org.gnome.desktop.interface toolkit-accessibility true 2>/dev/null || true
gsettings set org.gnome.desktop.a11y.applications screen-reader-enabled true 2>/dev/null || true

printf 'Coda throwaway test line 12345.\n' > /tmp/coda_throwaway.txt
cat > /tmp/coda_throwaway.html <<'HTML'
<!doctype html><html><head><title>Coda throwaway page</title></head><body>
<h1>Coda throwaway page</h1>
<p>Throwaway text for the Linux adapter check.</p>
<textarea id="t" rows="6" cols="50" aria-label="Throwaway field" autofocus>Coda throwaway test line 12345.</textarea>
<button>Save</button><button>Cancel</button>
</body></html>
HTML
cp /tmp/coda_throwaway.html "$HOME/coda_throwaway.html"   # snaps cannot read /tmp
if command -v soffice >/dev/null 2>&1; then
  rm -rf /tmp/coda_lo_profile
  timeout 90 soffice --headless --norestore --convert-to odt --outdir /tmp \
    -env:UserInstallation=file:///tmp/coda_lo_profile /tmp/coda_throwaway.txt \
    >/tmp/lo_convert.log 2>&1 || true
fi
echo "--- throwaway files:"; ls -la /tmp/coda_throwaway.* 2>&1

# Portals: GTK4 apps (GNOME Text Editor) need org.freedesktop.portal.Settings answerable.
pkill -f xdg-desktop-portal >/dev/null 2>&1 || true
sleep 0.5
for bin in /usr/libexec/xdg-desktop-portal-gtk /usr/libexec/xdg-desktop-portal; do
  if [ -x "$bin" ]; then
    setsid "$bin" >/tmp/"$(basename "$bin")".log 2>&1 < /dev/null &
    sleep 1.5
  fi
done
sleep 1
pgrep -af xdg-desktop-portal | head -5
