using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows.Automation;

namespace SweetyVisibleToasts {
 public static class Reader {
  // Visible OS-owned toast banners only. No notification database, history scraping or UI input.
  public static List<Dictionary<string,string>> Read() {
   var output=new List<Dictionary<string,string>>();
   var windows=AutomationElement.RootElement.FindAll(TreeScope.Children,Condition.TrueCondition);
   foreach(AutomationElement window in windows) {
    try {
     if(window.Current.IsOffscreen)continue;
     string name=window.Current.Name??"";
     if(!name.StartsWith("New notification",StringComparison.OrdinalIgnoreCase) && !name.StartsWith("नई सूचना",StringComparison.OrdinalIgnoreCase))continue;
     var process=Process.GetProcessById(window.Current.ProcessId);
     string path=process.MainModule.FileName,root=Environment.GetFolderPath(Environment.SpecialFolder.Windows);
     bool osShell=(process.ProcessName=="ShellExperienceHost" || process.ProcessName=="ShellHost") && path.StartsWith(Path.Combine(root,"SystemApps")+"\\",StringComparison.OrdinalIgnoreCase);
     osShell|=process.ProcessName.Equals("explorer",StringComparison.OrdinalIgnoreCase) && path.Equals(Path.Combine(root,"explorer.exe"),StringComparison.OrdinalIgnoreCase);
     if(!osShell)continue;
     var texts=window.FindAll(TreeScope.Descendants,new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Text));
     var parts=new List<string>();
     foreach(AutomationElement text in texts) {
      if(parts.Count>=30)break;
      if(text.Current.IsOffscreen || text.Current.IsPassword)continue;
      string s=(text.Current.Name??"").Trim();
      if(s.Length>0 && !parts.Contains(s))parts.Add(s.Length>1000?s.Substring(0,1000):s);
     }
     if(parts.Count==0)continue;
     string app=name.StartsWith("New notification from ",StringComparison.OrdinalIgnoreCase)?name.Substring(22).Trim(' ','.'):parts[0];
     string title=parts.Count>1?parts[1]:parts[0];
     string body=String.Join("\n",parts.Skip(parts.Count>1?2:1));
     output.Add(new Dictionary<string,string>{{"app",app},{"title",title},{"text",body},{"window",window.Current.NativeWindowHandle.ToString()}});
     if(output.Count>=5)break;
    } catch { /* Protected or disappearing OS window: skip; never broaden the reader. */ }
   }
   return output;
  }
 }
}
