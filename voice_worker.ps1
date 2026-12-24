$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
Add-Type -AssemblyName System.Web.Extensions
try {
 Add-Type -ReferencedAssemblies @([System.Speech.Recognition.SpeechRecognitionEngine].Assembly.Location,[System.Web.Script.Serialization.JavaScriptSerializer].Assembly.Location) -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Speech.Recognition;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Collections.Generic;
public static class LocalDictation {
 public static void Run(string culture) {
  RecognizerInfo selected=null;
  foreach(var info in SpeechRecognitionEngine.InstalledRecognizers()) if(info.Culture.Name==culture) {selected=info;break;}
  if(selected==null) throw new InvalidOperationException("Local speech engine for this language is not installed");
  var json=new JavaScriptSerializer();var gate=new object();var confirmed=new StringBuilder();string partial="";bool completed=false;string failure="";
  using(var engine=new SpeechRecognitionEngine(selected)) {
   engine.LoadGrammar(new DictationGrammar());engine.SetInputToDefaultAudioDevice();
   engine.EndSilenceTimeout=TimeSpan.FromMilliseconds(650);engine.EndSilenceTimeoutAmbiguous=TimeSpan.FromMilliseconds(1000);
   engine.SpeechHypothesized += (sender,e)=>{lock(gate) partial=e.Result.Text;};
   engine.SpeechRecognized += (sender,e)=>{lock(gate){if(confirmed.Length>0&&!culture.StartsWith("zh"))confirmed.Append(' ');confirmed.Append(e.Result.Text);partial="";}};
   engine.RecognizeCompleted += (sender,e)=>{lock(gate){completed=true;if(e.Error!=null)failure=e.Error.Message;}};
   engine.RecognizeAsync(RecognizeMode.Multiple);
   var stop=new ManualResetEventSlim(false);var reader=new Thread(()=>{try{Console.In.ReadLine();}catch{}finally{stop.Set();}});reader.IsBackground=true;reader.Start();var watch=Stopwatch.StartNew();bool finalizing=false;long finishAt=0;
   for(;;) {
    if(!finalizing&&(stop.IsSet||watch.ElapsedMilliseconds>=90000)){finalizing=true;finishAt=watch.ElapsedMilliseconds;engine.RecognizeAsyncStop();}
    string text,guess,error;bool done;
    lock(gate){text=confirmed.ToString();guess=partial;error=failure;done=completed;}
    if(done||finalizing&&watch.ElapsedMilliseconds-finishAt>4000){
     if(!done)engine.RecognizeAsyncCancel();
     var final=new Dictionary<string,object>{{"state",error.Length>0?"error":"done"},{"text",text},{"error",error}};
     Console.WriteLine(json.Serialize(final));Console.Out.Flush();break;
    }
    var row=new Dictionary<string,object>{{"state",finalizing?"finishing":"recording"},{"text",text},{"partial",guess},{"level",engine.AudioLevel}};
    Console.WriteLine(json.Serialize(row));Console.Out.Flush();Thread.Sleep(150);
   }
  }
 }
}
'@
 if($env:RYO_VOICE_COMPILE_ONLY -eq '1') { @{compiled=$true;recognizers=@([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | ForEach-Object {$_.Culture.Name})}|ConvertTo-Json -Compress }
 else { [LocalDictation]::Run($env:RYO_VOICE_CULTURE) }
} catch { @{state='error';error=$_.Exception.Message}|ConvertTo-Json -Compress }
