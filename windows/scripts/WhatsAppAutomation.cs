using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Automation;

namespace MaxWhatsApp {
    // No coordinate clicks or blind Enter presses. Unsupported layouts fail closed.
    public static class Automation {
        [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent,ChildCallback callback,IntPtr state);
        private delegate bool ChildCallback(IntPtr window,IntPtr state);
        [DllImport("oleacc.dll")] private static extern int AccessibleObjectFromWindow(IntPtr window,uint objectId,ref Guid interfaceId,[MarshalAs(UnmanagedType.Interface)] out object accessible);
        private static void InitializeAccessibility(AutomationElement window) {
            // Ask the supported MSAA/UIA client APIs for embedded renderer providers.
            // Chromium-based views can expose only the host chrome until an AT client connects.
            // No browser flags, app restart, security setting or direct WM_GETOBJECT injection.
            var handles=new List<IntPtr>{new IntPtr(window.Current.NativeWindowHandle)};
            EnumChildWindows(handles[0],delegate(IntPtr child,IntPtr state){if(handles.Count<32)handles.Add(child);return handles.Count<32;},IntPtr.Zero);
            foreach(var handle in handles) {
                object accessible=null;var iid=new Guid("618736e0-3c3d-11cf-810c-00aa00389b71");
                try {AccessibleObjectFromWindow(handle,0xFFFFFFFC,ref iid,out accessible);AutomationElement.FromHandle(handle);}
                catch(COMException) {} catch(ElementNotAvailableException) {}
                finally {if(accessible!=null && Marshal.IsComObject(accessible))Marshal.ReleaseComObject(accessible);}
            }
        }
        private sealed class Scene {
            public AutomationElement Window, Composer, Send;
        }
        private static string Key(string value) {
            return Regex.Replace((value ?? "").Trim(), @"\s+", " ").ToLowerInvariant();
        }
        private static string Digits(string value) { return Regex.Replace(value ?? "", "[^0-9]", ""); }
        private static string Name(AutomationElement element) {
            try { return element.Current.Name ?? ""; } catch { return ""; }
        }
        private static bool Visible(AutomationElement element) {
            try { return !element.Current.IsOffscreen && element.Current.IsEnabled && !element.Current.BoundingRectangle.IsEmpty; }
            catch { return false; }
        }
        private static List<AutomationElement> Elements(AutomationElement root) {
            var result = new List<AutomationElement>();
            foreach (AutomationElement element in root.FindAll(TreeScope.Descendants, Condition.TrueCondition)) {
                if (result.Count > 8000) throw new InvalidOperationException("WhatsApp accessibility tree too large; no send attempted.");
                if (Visible(element)) result.Add(element);
            }
            return result;
        }
        private static AutomationElement FindWindow(long handle) {
            if (handle != 0) {
                var existing = AutomationElement.FromHandle(new IntPtr(handle));
                if (existing == null || !IsWhatsApp(existing)) throw new InvalidOperationException("Verified WhatsApp window changed.");
                return existing;
            }
            var windows = new List<AutomationElement>();
            foreach (AutomationElement window in AutomationElement.RootElement.FindAll(TreeScope.Children,
                         new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Window))) {
                if (IsWhatsApp(window)) windows.Add(window);
            }
            if (windows.Count != 1) throw new InvalidOperationException("Open one logged-in WhatsApp Desktop window, then retry.");
            return windows[0];
        }
        private static bool IsWhatsApp(AutomationElement window) {
            try {
                string title = Name(window);
                string process = Process.GetProcessById(window.Current.ProcessId).ProcessName;
                return title.IndexOf("WhatsApp", StringComparison.OrdinalIgnoreCase) >= 0 &&
                    process.StartsWith("WhatsApp", StringComparison.OrdinalIgnoreCase);
            } catch { return false; }
        }
        private static string Text(AutomationElement element) {
            object pattern;
            if (element.TryGetCurrentPattern(ValuePattern.Pattern, out pattern))
                return ((ValuePattern)pattern).Current.Value.Replace("\r\n", "\n").TrimEnd('\r', '\n');
            if (element.TryGetCurrentPattern(TextPattern.Pattern, out pattern))
                return ((TextPattern)pattern).DocumentRange.GetText(4096).Replace("\r\n", "\n").TrimEnd('\r', '\n');
            return "";
        }
        private static AutomationElement Composer(AutomationElement window, List<AutomationElement> all, string message, bool exact) {
            Rect bounds = window.Current.BoundingRectangle;
            var matches = new List<AutomationElement>();
            foreach (var element in all) {
                if (element.Current.ControlType != ControlType.Edit && element.Current.ControlType != ControlType.Document) continue;
                Rect r = element.Current.BoundingRectangle;
                if (r.Top < bounds.Top + bounds.Height * 0.55) continue;
                string name = Key(Name(element));
                if (name.Contains("search") || name.Contains("खोज")) continue;
                string value = Text(element);
                bool named = name == "type a message" || name == "message" || name == "message input" ||
                    name == "message input box" || name == "मैसेज लिखें" || name == "संदेश लिखें";
                if (exact ? value == message : named && value.Length == 0) matches.Add(element);
            }
            if (matches.Count != 1) throw new InvalidOperationException("A unique matching WhatsApp message draft was not exposed. No send attempted.");
            return matches[0];
        }
        private static bool SendName(string name) {
            name = Key(name);
            return name == "send" || name == "send message" || name == "भेजें" || name == "भेजो" ||
                Regex.IsMatch(name, @"^send\s*\(enter\)$");
        }
        private static AutomationElement SendButton(List<AutomationElement> all, AutomationElement composer) {
            Rect input = composer.Current.BoundingRectangle;
            var matches = all.Where(e => e.Current.ControlType == ControlType.Button && SendName(Name(e)) &&
                e.Current.BoundingRectangle.Top >= input.Top - 100 && e.Current.BoundingRectangle.Left >= input.Left - 100).ToList();
            if (matches.Count != 1) throw new InvalidOperationException("Unique WhatsApp Send button not exposed. No keyboard fallback is used.");
            return matches[0];
        }
        private static void Invoke(AutomationElement element) {
            object value;
            if (!element.TryGetCurrentPattern(InvokePattern.Pattern, out value))
                throw new InvalidOperationException("WhatsApp control does not support accessibility Invoke.");
            ((InvokePattern)value).Invoke();
        }
        private static AutomationElement ContactPanel(AutomationElement window, List<AutomationElement> all) {
            Rect bounds = window.Current.BoundingRectangle;
            var panels = all.Where(e => {
                string n = Key(Name(e));
                return (n == "contact info" || n == "contact information" || n == "contact details" || n == "संपर्क जानकारी") &&
                    e.Current.ControlType != ControlType.Text && e.Current.BoundingRectangle.Width > 180 &&
                    e.Current.BoundingRectangle.Left >= bounds.Left + bounds.Width * 0.35;
            }).OrderBy(e => e.Current.BoundingRectangle.Width).ToList();
            if (panels.Count > 0) return panels[0];
            foreach (var heading in all.Where(e => Key(Name(e)) == "contact info" || Key(Name(e)) == "contact information")) {
                var parent = TreeWalker.ControlViewWalker.GetParent(heading);
                for (int depth = 0; parent != null && depth < 8; depth++, parent = TreeWalker.ControlViewWalker.GetParent(parent)) {
                    Rect r = parent.Current.BoundingRectangle;
                    if (r.Width > 180 && r.Height > bounds.Height * 0.45 && r.Left >= bounds.Left + bounds.Width * 0.35)
                        return parent;
                }
            }
            return null;
        }
        private static void VerifyPhone(AutomationElement window, List<AutomationElement> all, AutomationElement composer, string label, string phone) {
            Rect bounds = window.Current.BoundingRectangle, input = composer.Current.BoundingRectangle;
            var headers = all.Where(e => {
                if (e.Current.ControlType != ControlType.Button) return false;
                Rect r = e.Current.BoundingRectangle;
                string n = Key(Name(e)), expected = Key(label);
                bool labelMatch = n == expected || n.StartsWith(expected + ",") || n.StartsWith(expected + " ");
                return r.Left >= input.Left - 80 && r.Top < bounds.Top + Math.Min(260, bounds.Height * 0.28) &&
                    (labelMatch || Digits(Name(e)) == phone);
            }).ToList();
            // A phone explicitly exposed in the conversation header is sufficient.
            if (headers.Count == 1 && Digits(Name(headers[0])) == phone) return;
            AutomationElement panel = ContactPanel(window, all);
            if (panel == null) {
                if (headers.Count != 1) throw new InvalidOperationException("Recipient header not unique. Set the exact WhatsApp display label in Max Contacts, or open Contact info manually.");
                Invoke(headers[0]);
                Thread.Sleep(350);
                all = Elements(window); panel = ContactPanel(window, all);
            }
            if (panel == null) throw new InvalidOperationException("WhatsApp Contact info panel is not accessible on this layout. No send attempted.");
            var details = Elements(panel);
            if (!details.Any(e => Digits(Name(e)) == phone || Digits(Text(e)) == phone))
                throw new InvalidOperationException("The visible recipient phone does not match the saved contact. No send attempted.");
            Rect p = panel.Current.BoundingRectangle;
            var close = all.Where(e => {
                string n = Key(Name(e)); Rect r = e.Current.BoundingRectangle;
                return e.Current.ControlType == ControlType.Button &&
                    (n == "close" || n == "back" || n == "close contact info" || n == "वापस" || n == "बंद करें") &&
                    r.Left >= p.Left - 10 && r.Top >= p.Top - 10 && r.Top < p.Top + 130;
            }).ToList();
            if (close.Count != 1) throw new InvalidOperationException("Close Contact info manually and retry. No send attempted.");
            Invoke(close[0]); Thread.Sleep(200);
        }
        private static Scene Check(long handle, string label, string phone, string message) {
            AutomationElement window = FindWindow(handle);
            var all = Elements(window);
            AutomationElement composer = Composer(window, all, message, true);
            VerifyPhone(window, all, composer, label, phone);
            all = Elements(window);
            composer = Composer(window, all, message, true);
            return new Scene { Window = window, Composer = composer, Send = SendButton(all, composer) };
        }
        private static AutomationElement NewChatPanel(AutomationElement window) {
            var all=Elements(window); Rect bounds=window.Current.BoundingRectangle;
            var names=new HashSet<string>{"new chat","new message","नई चैट","नया संदेश"};
            foreach(var heading in all.Where(e=>names.Contains(Key(Name(e))) && e.Current.ControlType!=ControlType.Button)) {
                var parent=heading;
                for(int depth=0;parent!=null && depth<8;depth++,parent=TreeWalker.ControlViewWalker.GetParent(parent)) {
                    Rect r=parent.Current.BoundingRectangle;
                    if(r.Width>220 && r.Height>bounds.Height*.38 && r.Width<bounds.Width*.85)return parent;
                }
            }
            return null;
        }
        private static bool ExactContact(AutomationElement row,string label) {
            if(Key(Name(row))==Key(label))return true;
            return Elements(row).Any(e=>e.Current.ControlType==ControlType.Text && Key(Name(e))==Key(label));
        }
        private static void SelectRow(AutomationElement row) {
            object pattern;
            if(row.TryGetCurrentPattern(InvokePattern.Pattern,out pattern)){((InvokePattern)pattern).Invoke();return;}
            if(row.TryGetCurrentPattern(SelectionItemPattern.Pattern,out pattern)){((SelectionItemPattern)pattern).Select();return;}
            throw new InvalidOperationException("WhatsApp contact row cannot be selected through accessibility; no keyboard/coordinate fallback.");
        }
        private static bool MoreResults(AutomationElement panel) {
            object pattern;
            var elements=Elements(panel);elements.Add(panel);
            return elements.Any(e=>e.TryGetCurrentPattern(ScrollPattern.Pattern,out pattern) && ((ScrollPattern)pattern).Current.VerticallyScrollable && ((ScrollPattern)pattern).Current.VerticalViewSize<100);
        }
        private static string ProviderSummary(AutomationElement window) {
            var all=Elements(window);
            var raw=window.FindAll(TreeScope.Descendants,Condition.TrueCondition);
            var rawRoles=new Dictionary<string,int>();var hosts=new HashSet<string>();
            foreach(AutomationElement element in raw) {
                string role=element.Current.ControlType.ProgrammaticName;
                rawRoles[role]=rawRoles.ContainsKey(role)?rawRoles[role]+1:1;
                if(element.Current.NativeWindowHandle!=0)hosts.Add(element.Current.ClassName+"/"+element.Current.FrameworkId);
            }
            var roles=all.GroupBy(e=>e.Current.ControlType.ProgrammaticName).Select(g=>g.Key+":"+g.Count());
            var labels=new HashSet<string>{"new chat","new message","search or start a new chat","contact info","back","type a message"};
            var actions=all.Where(e=>labels.Contains(Key(Name(e)))).Select(e=>Key(Name(e))+"="+e.Current.ControlType.ProgrammaticName);
            return " Provider="+window.Current.FrameworkId+"; nodes="+all.Count+"/"+raw.Count+"; roles="+String.Join(",",roles)+"; controls="+String.Join(",",actions)+"; raw="+String.Join(",",rawRoles.Select(p=>p.Key+":"+p.Value))+"; hosts="+String.Join(",",hosts)+".";
        }
        private static string ReadContactPhone(AutomationElement window,string label) {
            var all=Elements(window);var composer=Composer(window,all,"",false);
            var panel=ContactPanel(window,all);Rect bounds=window.Current.BoundingRectangle;
            if(panel==null) {
                Rect input=composer.Current.BoundingRectangle;
                var headers=all.Where(e=>e.Current.ControlType==ControlType.Button &&
                    (Key(Name(e))==Key(label)||Key(Name(e)).StartsWith(Key(label)+",")) &&
                    e.Current.BoundingRectangle.Left>=input.Left-80 && e.Current.BoundingRectangle.Top<bounds.Top+Math.Min(260,bounds.Height*.28)).ToList();
                if(headers.Count!=1)throw new InvalidOperationException("Selected WhatsApp recipient header is not unique; no message was prepared.");
                Invoke(headers[0]);Thread.Sleep(350);all=Elements(window);panel=ContactPanel(window,all);
            }
            if(panel==null)throw new InvalidOperationException("WhatsApp contact profile is not exposed on this layout. Open the contact profile manually; no duplicate contact save is required.");
            var numbers=new HashSet<string>();
            foreach(var item in Elements(panel))foreach(string value in new[]{Name(item),Text(item)}) {
                string s=(value??"").Trim();string digits=Digits(s);
                if(Regex.IsMatch(s,@"^\+[0-9 ()-]+$") && Regex.IsMatch(digits,"^[1-9][0-9]{7,14}$"))numbers.Add(digits);
            }
            if(numbers.Count!=1)throw new InvalidOperationException("WhatsApp profile did not expose one verified international phone number. No recipient was guessed.");
            Rect p=panel.Current.BoundingRectangle;
            var closes=all.Where(e=>e.Current.ControlType==ControlType.Button &&
                new[]{"close","back","close contact info","वापस","बंद करें"}.Contains(Key(Name(e))) &&
                e.Current.BoundingRectangle.Left>=p.Left-10 && e.Current.BoundingRectangle.Top>=p.Top-10 && e.Current.BoundingRectangle.Top<p.Top+130).ToList();
            if(closes.Count!=1)throw new InvalidOperationException("Close WhatsApp Contact info manually; recipient was not saved or sent.");
            Invoke(closes[0]);Thread.Sleep(150);return numbers.Single();
        }
        private static Dictionary<string,object> Lookup(string label) {
            if(String.IsNullOrWhiteSpace(label)||label.Length>100||label.Any(c=>Char.IsControl(c)))throw new ArgumentException("Use the exact saved WhatsApp contact name.");
            AutomationElement window=null;
            for(int attempt=0;attempt<12;attempt++) {
                try{window=FindWindow(0);break;}catch(InvalidOperationException){if(attempt==11)throw;Thread.Sleep(400);}
            }
            var handler=new AutomationFocusChangedEventHandler(delegate(object sender,AutomationFocusChangedEventArgs args){});
            try {
                System.Windows.Automation.Automation.AddAutomationFocusChangedEventHandler(handler);
                InitializeAccessibility(window);
                for(int attempt=0;attempt<8;attempt++) {
                    if(Elements(window).Any(e=>e.Current.ControlType==ControlType.Edit || e.Current.ControlType==ControlType.Document))break;
                    Thread.Sleep(200);
                }
                return LookupAccessible(window,label);
            } finally {System.Windows.Automation.Automation.RemoveAutomationFocusChangedEventHandler(handler);}
        }
        private static Dictionary<string,object> LookupAccessible(AutomationElement window,string label) {
            var panel=NewChatPanel(window);
            if(panel==null) {
                var buttons=Elements(window).Where(e=>e.Current.ControlType==ControlType.Button &&
                    new[]{"new chat","new message","नई चैट","नया संदेश"}.Contains(Key(Name(e)))).ToList();
                if(buttons.Count!=1)throw new InvalidOperationException("WhatsApp New chat control is not accessible on this layout. No duplicate contact save is required."+ProviderSummary(window));
                Invoke(buttons[0]);Thread.Sleep(300);panel=NewChatPanel(window);
            }
            if(panel==null)throw new InvalidOperationException("WhatsApp contact picker could not be verified. No chat/message was selected.");
            var searches=Elements(panel).Where(e=>e.Current.ControlType==ControlType.Edit &&
                (Key(Name(e)).Contains("search")||Key(Name(e)).Contains("खोज"))).ToList();
            object valuePattern;
            if(searches.Count!=1||!searches[0].TryGetCurrentPattern(ValuePattern.Pattern,out valuePattern)||((ValuePattern)valuePattern).Current.IsReadOnly)
                throw new InvalidOperationException("WhatsApp saved-contact search is not exposed. No message was typed.");
            ((ValuePattern)valuePattern).SetValue(label);
            AutomationElement selected=null;int stable=0;
            for(int attempt=0;attempt<14;attempt++) {
                Thread.Sleep(350);panel=NewChatPanel(window);
                if(panel==null)throw new InvalidOperationException("WhatsApp contact picker changed during search.");
                var all=Elements(panel);
                var rows=all.Where(e=>(e.Current.ControlType==ControlType.ListItem||e.Current.ControlType==ControlType.DataItem)&&ExactContact(e,label)).ToList();
                if(rows.Count==0)rows=all.Where(e=>e.Current.ControlType==ControlType.Button && Key(Name(e))==Key(label)).ToList();
                if(rows.Count>1)throw new InvalidOperationException("More than one saved WhatsApp contact has this exact name. Specify a unique name or select the intended chat; no contact needs saving again.");
                if(rows.Count==1&&!MoreResults(panel)){selected=rows[0];if(++stable>=3)break;}else{selected=null;stable=0;}
            }
            if(selected==null||stable<3)throw new InvalidOperationException("A unique saved WhatsApp contact was not verified. Say its exact saved name; no number was guessed and nothing was sent.");
            SelectRow(selected);Thread.Sleep(350);
            string phone=ReadContactPhone(window,label);
            return new Dictionary<string,object>{{"ok",true},{"state","resolved"},{"source","whatsapp"},{"name",label},{"label",label},{"phone",phone},{"handle",(long)window.Current.NativeWindowHandle}};
        }
        public static Dictionary<string, object> Run(string mode, string label, string phone, string message, long handle) {
            if(mode=="lookup")return Lookup(label);
            if (mode == "voicecall" || mode == "videocall") {
                if (!Regex.IsMatch(phone ?? "", "^[1-9][0-9]{7,14}$")) throw new ArgumentException("Invalid recipient");
                AutomationElement window = FindWindow(0);
                var all = Elements(window);
                var input = Composer(window, all, "", false);
                VerifyPhone(window, all, input, label, phone);
                all = Elements(window); input = Composer(window, all, "", false);
                Rect bounds = window.Current.BoundingRectangle;
                var calls = all.Where(e => {
                    if (e.Current.ControlType != ControlType.Button) return false;
                    string n = Key(Name(e)); Rect r = e.Current.BoundingRectangle;
                    bool match = mode == "videocall" ? (n == "video call" || n == "start video call" || n == "वीडियो कॉल") :
                        (n == "voice call" || n == "audio call" || n == "start voice call" || n == "call" || n == "वॉइस कॉल");
                    return match && r.Top < bounds.Top + Math.Min(260, bounds.Height * 0.28) && r.Left >= input.Current.BoundingRectangle.Left;
                }).ToList();
                if (calls.Count != 1) throw new InvalidOperationException("Unique verified WhatsApp call control not exposed; no call attempted.");
                Invoke(calls[0]);
                return new Dictionary<string, object> {{"ok",true},{"state","call_requested"},{"phone",phone}};
            }
            if (!Regex.IsMatch(phone ?? "", "^[1-9][0-9]{7,14}$") || String.IsNullOrWhiteSpace(message) || message.Length > 2000)
                throw new ArgumentException("Invalid recipient or message");
            Scene scene = null;
            Exception last = null;
            int attempts = mode == "prepare" ? 12 : 1;
            for (int i = 0; i < attempts; i++) {
                try { scene = Check(handle, label, phone, message); break; }
                catch (Exception error) {
                    last = error;
                    bool loading = error is ElementNotAvailableException || error.Message.StartsWith("Open one") ||
                        error.Message.StartsWith("A unique matching WhatsApp message draft");
                    if (!loading) break;
                    if (i + 1 < attempts) Thread.Sleep(500);
                }
            }
            if (scene == null) throw new InvalidOperationException(last == null ? "WhatsApp not ready" : last.Message);
            long actualHandle = scene.Window.Current.NativeWindowHandle;
            if (mode == "prepare") return new Dictionary<string, object> {
                {"ok", true}, {"handle", actualHandle}, {"phone", phone}, {"draft", message}, {"state", "verified"}
            };
            if (mode != "send") throw new ArgumentException("Unsupported WhatsApp mode");
            Invoke(scene.Send); // The only message-sending operation in the adapter.
            for (int i = 0; i < 12; i++) {
                Thread.Sleep(200);
                try {
                    if (Text(scene.Composer).Length == 0) return new Dictionary<string, object> {
                        {"ok", true}, {"state", "submitted"}
                    };
                } catch { break; }
            }
            return new Dictionary<string, object> { {"ok", true}, {"state", "unknown"} };
        }
    }
}
