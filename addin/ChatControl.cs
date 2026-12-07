using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace SwChat
{
    /// <summary>Einfache Konfiguration aus %LOCALAPPDATA%\SwChat\config.txt (Zeilen "schlüssel=wert") und Protokoll.</summary>
    internal static class Config
    {
        public static string Url = "http://127.0.0.1:8000";
        public static string Project = "";   // Projektordner mit dem Backend (uv run sw-web)
        public static string Uv = "uv";

        public static string Dir
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SwChat"); }
        }

        public static void Load()
        {
            try
            {
                string file = Path.Combine(Dir, "config.txt");
                if (!File.Exists(file)) return;
                foreach (string line in File.ReadAllLines(file))
                {
                    int i = line.IndexOf('=');
                    if (i <= 0) continue;
                    string key = line.Substring(0, i).Trim().ToLowerInvariant();
                    string val = line.Substring(i + 1).Trim();
                    if (key == "url") Url = val;
                    else if (key == "project") Project = val;
                    else if (key == "uv") Uv = val;
                }
            }
            catch (Exception ex) { Log("Config Fehler: " + ex.Message); }
        }

        public static void Log(string message)
        {
            try
            {
                Directory.CreateDirectory(Dir);
                File.AppendAllText(Path.Combine(Dir, "addin.log"), DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + message + Environment.NewLine);
            }
            catch { }
        }
    }

    /// <summary>Startet bei Bedarf das Python-Backend (uv run sw-web) und beendet es mit SolidWorks wieder.</summary>
    internal static class Backend
    {
        private static Process _started;

        public static bool IsUp()
        {
            try
            {
                var uri = new Uri(Config.Url);
                using (var c = new TcpClient())
                {
                    IAsyncResult r = c.BeginConnect(uri.Host, uri.Port, null, null);
                    return r.AsyncWaitHandle.WaitOne(600) && c.Connected;
                }
            }
            catch { return false; }
        }

        /// <summary>Gibt null zurück, wenn das Backend läuft, sonst eine Fehlermeldung.</summary>
        public static string EnsureRunning()
        {
            if (IsUp()) return null;
            if (string.IsNullOrEmpty(Config.Project) || !Directory.Exists(Config.Project))
                return "Backend nicht erreichbar (" + Config.Url + ") und kein Projektordner in config.txt eingetragen.";
            try
            {
                string log = Path.Combine(Config.Dir, "backend.log");
                var psi = new ProcessStartInfo
                {
                    FileName = "cmd.exe",
                    Arguments = "/c \"\"" + Config.Uv + "\" run --no-sync --directory \"" + Config.Project + "\" sw-web > \"" + log + "\" 2>&1\"",
                    WorkingDirectory = Config.Project,
                    UseShellExecute = false,
                    CreateNoWindow = true
                };
                _started = Process.Start(psi);
                Config.Log("Backend gestartet, PID " + _started.Id);
            }
            catch (Exception ex)
            {
                return "Backend konnte nicht gestartet werden: " + ex.Message;
            }
            for (int i = 0; i < 90; i++) // bis ca. 45 s warten (Start lädt die Analyse-Bibliotheken vor)
            {
                if (IsUp()) return null;
                System.Threading.Thread.Sleep(500);
            }
            return "Backend startet nicht. Details: " + Path.Combine(Config.Dir, "backend.log");
        }

        public static void StopIfStarted()
        {
            try
            {
                if (_started != null && !_started.HasExited)
                {
                    var kill = new ProcessStartInfo("taskkill", "/T /F /PID " + _started.Id) { CreateNoWindow = true, UseShellExecute = false };
                    Process.Start(kill);
                    Config.Log("Backend beendet");
                }
            }
            catch (Exception ex) { Config.Log("Backend-Stopp Fehler: " + ex.Message); }
            _started = null;
        }
    }

    /// <summary>Inhalt des Task Panes: schmale Leiste mit zwei Knöpfen und darunter die Web-Oberfläche (WebView2).</summary>
    [ComVisible(true)]
    [Guid("C69ECDAC-DFE2-4880-9297-AA4435699CB0")]
    [ProgId(ChatControl.ControlProgId)]
    public class ChatControl : UserControl
    {
        public const string ControlProgId = "SwChat.ChatControl";

        private readonly WebView2 _web = new WebView2();
        private readonly Label _status = new Label();
        private readonly Panel _bar = new Panel();
        private bool _started;

        public ChatControl()
        {
            BackColor = Color.FromArgb(19, 19, 20);

            _bar.Dock = DockStyle.Top;
            _bar.Height = 28;
            _bar.BackColor = Color.FromArgb(30, 31, 32);
            var reload = MakeButton("Neu laden", DockStyle.Left);
            reload.Click += (s, e) => Reload();
            var browser = MakeButton("Im Browser öffnen", DockStyle.Right);
            browser.Click += (s, e) =>
            {
                try { Process.Start(new ProcessStartInfo(Config.Url) { UseShellExecute = true }); } catch { }
            };
            _bar.Controls.Add(browser);
            _bar.Controls.Add(reload);

            _status.Dock = DockStyle.Fill;
            _status.ForeColor = Color.Gainsboro;
            _status.BackColor = Color.FromArgb(19, 19, 20);
            _status.Padding = new Padding(16);
            _status.Text = "KI-Assistent wird gestartet …";

            _web.Dock = DockStyle.Fill;
            _web.Visible = false;

            Controls.Add(_web);
            Controls.Add(_status);
            Controls.Add(_bar);
        }

        private static Button MakeButton(string text, DockStyle dock)
        {
            return new Button
            {
                Text = text,
                Dock = dock,
                AutoSize = true,
                FlatStyle = FlatStyle.Flat,
                ForeColor = Color.Gainsboro,
                BackColor = Color.FromArgb(30, 31, 32),
                Cursor = Cursors.Hand
            };
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            if (_started) return;
            _started = true;
            BeginInvoke(new Action(async () => await StartAsync()));
        }

        private void Reload()
        {
            if (_web.CoreWebView2 != null) _web.CoreWebView2.Reload();
            else BeginInvoke(new Action(async () => await StartAsync()));
        }

        private void ShowStatus(string text)
        {
            _status.Text = text;
            _status.Visible = true;
            _web.Visible = false;
        }

        private async Task StartAsync()
        {
            try
            {
                Config.Load();
                ShowStatus("Verbinde mit dem Backend …");
                string error = await Task.Run(() => Backend.EnsureRunning());
                if (error != null)
                {
                    Config.Log(error);
                    ShowStatus(error);
                    return;
                }

                if (_web.CoreWebView2 == null)
                {
                    string data = Path.Combine(Config.Dir, "WebView2");
                    Directory.CreateDirectory(data);
                    var env = await CoreWebView2Environment.CreateAsync(null, data);
                    await _web.EnsureCoreWebView2Async(env);
                    _web.CoreWebView2.PermissionRequested += OnPermissionRequested;
                }
                _web.CoreWebView2.Navigate(Config.Url);
                _status.Visible = false;
                _web.Visible = true;
                Config.Log("WebView2 zeigt " + Config.Url);
            }
            catch (Exception ex)
            {
                Config.Log("StartAsync Fehler: " + ex);
                ShowStatus("Die Oberfläche konnte nicht geladen werden:\r\n" + ex.Message +
                           "\r\n\r\nTipp: „Im Browser öffnen“ (oben rechts) nutzt den normalen Browser.");
            }
        }

        /// <summary>Mikrofon nur für die eigene Oberfläche erlauben (Sprachmodus), alles andere ablehnen.</summary>
        private void OnPermissionRequested(object sender, CoreWebView2PermissionRequestedEventArgs e)
        {
            bool own = e.Uri != null && e.Uri.StartsWith(Config.Url, StringComparison.OrdinalIgnoreCase);
            e.State = own && e.PermissionKind == CoreWebView2PermissionKind.Microphone
                ? CoreWebView2PermissionState.Allow
                : CoreWebView2PermissionState.Deny;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) _web.Dispose();
            base.Dispose(disposing);
        }
    }
}
