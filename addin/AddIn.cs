// SolidWorks-Add-in "KI-Assistent": zeigt die Chat-Oberfläche (Web-UI aus diesem Projekt) als Task-Pane-Tab in SolidWorks.
// Registrierung: install.ps1 (regasm /codebase). Konfiguration: %LOCALAPPDATA%\SwChat\config.txt
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swpublished;

namespace SwChat
{
    [ComVisible(true)]
    [Guid("799BDF7B-D13E-400E-938C-CA157DBACD45")]
    [ProgId("SwChat.AddIn")]
    public class AddIn : ISwAddin   // Standard-ClassInterface (AutoDispatch): SetAddinCallbackInfo2 braucht IDispatch
    {
        private ISldWorks _sw;
        private ITaskpaneView _pane;
        private ChatControl _control;

        public bool ConnectToSW(object thisSW, int cookie)
        {
            try
            {
                Config.Load();
                Config.Log("ConnectToSW");
                _sw = (ISldWorks)thisSW;
                _sw.SetAddinCallbackInfo2(0, this, cookie);

                string icon = Path.Combine(Config.Dir, "icon.bmp");
                WriteIcon(icon);
                _pane = _sw.CreateTaskpaneView2(icon, "KI-Assistent");
                _control = _pane.AddControl(ChatControl.ControlProgId, "") as ChatControl;
                Config.Log("Task Pane erstellt, Control=" + (_control != null));
                return _control != null;
            }
            catch (Exception ex)
            {
                Config.Log("ConnectToSW Fehler: " + ex);
                return false;
            }
        }

        public bool DisconnectFromSW()
        {
            try
            {
                Config.Log("DisconnectFromSW");
                Backend.StopIfStarted();
                if (_pane != null)
                {
                    _pane.DeleteView();
                    Marshal.ReleaseComObject(_pane);
                    _pane = null;
                }
                _control = null;
                _sw = null;
                GC.Collect();
                GC.WaitForPendingFinalizers();
            }
            catch (Exception ex)
            {
                Config.Log("DisconnectFromSW Fehler: " + ex);
            }
            return true;
        }

        /// <summary>Kleines Symbol (Stern mit Farbverlauf) für den Task-Pane-Tab.</summary>
        private static void WriteIcon(string path)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                using (var bmp = new Bitmap(16, 16, PixelFormat.Format24bppRgb))
                using (var g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.Clear(Color.White);
                    var star = new GraphicsPath();
                    star.AddPolygon(new[]
                    {
                        new PointF(8f, 0.5f), new PointF(10f, 6f), new PointF(15.5f, 8f), new PointF(10f, 10f),
                        new PointF(8f, 15.5f), new PointF(6f, 10f), new PointF(0.5f, 8f), new PointF(6f, 6f)
                    });
                    using (var brush = new LinearGradientBrush(new Rectangle(0, 0, 16, 16), Color.FromArgb(66, 133, 244),
                               Color.FromArgb(217, 101, 112), 45f))
                    {
                        g.FillPath(brush, star);
                    }
                    bmp.Save(path, ImageFormat.Bmp);
                }
            }
            catch (Exception ex)
            {
                Config.Log("Icon Fehler: " + ex.Message);
            }
        }

        [ComRegisterFunction]
        public static void RegisterFunction(Type t)
        {
            string id = "{" + t.GUID.ToString().ToUpper() + "}";
            using (RegistryKey k = Registry.LocalMachine.CreateSubKey(@"SOFTWARE\SolidWorks\Addins\" + id))
            {
                k.SetValue(null, 0, RegistryValueKind.DWord);
                k.SetValue("Description", "KI-Assistent: SolidWorks per Chat steuern");
                k.SetValue("Title", "KI-Assistent");
            }
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(@"Software\SolidWorks\AddInsStartup\" + id))
            {
                k.SetValue(null, 1, RegistryValueKind.DWord); // beim SolidWorks-Start laden
            }
        }

        [ComUnregisterFunction]
        public static void UnregisterFunction(Type t)
        {
            string id = "{" + t.GUID.ToString().ToUpper() + "}";
            try { Registry.LocalMachine.DeleteSubKey(@"SOFTWARE\SolidWorks\Addins\" + id, false); } catch { }
            try { Registry.CurrentUser.DeleteSubKey(@"Software\SolidWorks\AddInsStartup\" + id, false); } catch { }
        }
    }
}
