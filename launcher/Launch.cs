// SPDX-License-Identifier: MIT
// .NET Framework 4.8. Built in the per-game workspace by launch.py.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Recomp {
    sealed class Command : Button {
        readonly bool primary, small;
        bool over;
        public bool Selected;
        public Command(bool main, bool link) {
            primary=main; small=link; FlatStyle=FlatStyle.Flat;
            FlatAppearance.BorderSize=0;
            Cursor=Cursors.Hand; DoubleBuffered=true; UseVisualStyleBackColor=false;
            BackColor=Theme.Surface;
        }
        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); over=true; Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); over=false; Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            Graphics g=e.Graphics;
            Color ink=Theme.Type, paper=BackColor;
            if (primary) {
                paper=Enabled ? (over ? ControlPaint.Light(Theme.Accent,.24f) : Theme.Accent) : Theme.Edge;
                ink=Art.C(0x12201e);
            } else if (small) {
                ink=over ? Theme.Type : Theme.Accent;
            } else if (Selected) {
                paper=ControlPaint.Light(Theme.Surface,.12f);
                ink=Theme.Accent;
            } else if (over && Enabled) {
                paper=ControlPaint.Light(Theme.Surface,.13f);
            }
            if (!Enabled && !primary) ink=Theme.Sub;
            g.Clear(paper);
            if (!primary && !small) {
                using(Pen pen=new Pen(Selected ? Theme.Accent : Theme.Edge,Selected?2:1))
                    g.DrawRectangle(pen,0,0,Width-1,Height-1);
            }
            Rectangle box=ClientRectangle;
            TextFormatFlags flags=TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|TextFormatFlags.NoPadding;
            flags |= small ? TextFormatFlags.Left : TextFormatFlags.HorizontalCenter;
            if (!ShowKeyboardCues) flags |= TextFormatFlags.HidePrefix;
            TextRenderer.DrawText(g,Text,Font,box,ink,flags);
            if (Focused && ShowFocusCues) ControlPaint.DrawFocusRectangle(g,Rectangle.Inflate(box,-4,-4),ink,paper);
        }
    }

    sealed class MissionCheck : CheckBox {
        protected override void OnPaint(PaintEventArgs e) {
            Graphics g=e.Graphics;
            g.Clear(BackColor);
            int k=Height*2/3, y=(Height-k)/2;
            using (Brush fill=new SolidBrush(Checked ? Theme.Accent:Art.C(0x091416))) g.FillRectangle(fill,1,y,k,k);
            using (Pen border=new Pen(Checked ? Theme.Accent:Theme.Sub,1)) g.DrawRectangle(border,1,y,k,k);
            if (Checked) using(Pen tick=new Pen(Theme.Surface,Math.Max(2,k/8))) {
                g.SmoothingMode=SmoothingMode.AntiAlias;
                g.DrawLines(tick,new Point[]{new Point(k/5,y+k/2),new Point(k*2/5,y+k*3/4),new Point(k*7/8,y+k/4)});
            }
            Rectangle box=new Rectangle(Height,0,Width-Height,Height);
            var flags=TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine;
            if(!ShowKeyboardCues) flags|=TextFormatFlags.HidePrefix;
            TextRenderer.DrawText(g,Text,Font,box,Enabled?Theme.Type:Theme.Sub,flags);
            if(Focused && ShowFocusCues) ControlPaint.DrawFocusRectangle(g,box);
        }
    }

    sealed class Window : Form {
        const int WidthUnits=880, HeightUnits=608;
        readonly string python, script, root, kit, preview, argsHome;
        readonly float scale;
        readonly Bitmap art;
        readonly Label headline, help, info, footer, detailLine;
        readonly Command change, back, select, folder, translated, original, go, details;
        readonly TextBox path;
        readonly Panel entry;
        readonly CheckBox mission;
        readonly ProgressBar progress;
        readonly StringBuilder log=new StringBuilder();
        bool installed, existing, setting, busy, seenPlay;
        string failure, disc="", build="";
        public string Preview { get { return preview; } }
        public Window(string[] args) {
            argsHome=args[2];python=args[0]; script=args[1]; root=Directory.GetParent(args[2]).FullName;
            for(int i=3;i<args.Length;i++) {
                switch(args[i]) {
                    case "--installed":installed=true; break;
                    case "--setup":setting=true; break;
                    case "--toolkit-zip":kit=args[++i]; break;
                    case "--preview":preview=args[++i]; break;
                }
            }
            Text=Theme.Name+"   ·   PCRecomp";
            StartPosition=FormStartPosition.CenterScreen;
            FormBorderStyle=FormBorderStyle.FixedSingle;
            MaximizeBox=false; MinimizeBox=true; ShowIcon=false;
            AutoScaleMode=AutoScaleMode.None; BackColor=Theme.Surface;
            DoubleBuffered=true; KeyPreview=true; AllowDrop=true;
            Rectangle screen=Screen.PrimaryScreen.WorkingArea;
            float dpi;
            using(Graphics g=CreateGraphics()) dpi=g.DpiX/96f;
            scale=preview!=null ? 1f : Math.Min(dpi,Math.Max(.66f,Math.Min(
                (screen.Width-20f)/WidthUnits,(screen.Height-58f)/HeightUnits)));
            ClientSize=new Size(S(WidthUnits),S(HeightUnits));
            art=Art.Poster();
            headline=Caption(40,252,419,44,30,Theme.Type,true);
            back=ActionAt(446,259,138,34,15,"&Go back",delegate { ShowPage(false,false); },false,true);
            change=ActionAt(593,255,247,42,15,"",delegate {
                if (setting) ShowPage(true,!existing);
                else ShowPage(true,false);
            },false,false);
            help=Caption(41,302,799,27,16,Theme.Sub,false);
            entry=new Panel { BackColor=Art.C(0x091416), Padding=new Padding(0) };
            Place(entry,40,344,531,46);
            entry.Paint+=delegate(object sender,PaintEventArgs e) {
                using(Pen pen=new Pen(path.Focused ? Theme.Accent : Theme.Edge,S(1)))
                    e.Graphics.DrawRectangle(pen,0,0,entry.Width-1,entry.Height-1);
            };
            path=new TextBox { BackColor=entry.BackColor, ForeColor=Theme.Type,
                BorderStyle=BorderStyle.None, Font=Face(16,false), MaxLength=1024, AllowDrop=true };
            entry.Controls.Add(path);
            path.SetBounds(S(14),(entry.Height-path.PreferredHeight)/2,entry.Width-S(27),path.PreferredHeight);
            path.Enter+=delegate { entry.Invalidate(); };path.Leave+=delegate { entry.Invalidate(); };
            path.DragEnter+=DragOn; path.DragDrop+=DropOn; DragEnter+=DragOn; DragDrop+=DropOn;
            select=ActionAt(583,344,128,46,16,"&Browse…",delegate { Browse(); },false,false);
            folder=ActionAt(722,344,118,46,16,"&Folder…",delegate { BrowseFolder(); },false,false);
            detailLine=Caption(41,344,795,44,19,Theme.Type,true);
            translated=ActionAt(40,412,184,49,16,"&Translated C",delegate { SetMode(false); },false,false);
            original=ActionAt(224,412,176,49,16,"&Original x86",delegate { SetMode(true); },false,false);
            mission=new MissionCheck {Text="Start in the first &mission", AutoSize=false, ForeColor=Theme.Type,
                BackColor=Theme.Surface,Font=Face(17,true),Cursor=Cursors.Hand,UseVisualStyleBackColor=false};
            Place(mission,452,406,387,31);
            Label sub=Caption(483,437,368,24,15,Theme.Sub,false); sub.Text=Theme.Mission;
            info=Caption(41,470,798,26,15,Theme.Sub,false);
            info.Text="Comparison builds skip movies and run without sound.";
            footer=Caption(41,518,485,34,16,Theme.Type,true);
            progress=new ProgressBar { Style=ProgressBarStyle.Marquee, MarqueeAnimationSpeed=25, Visible=false };
            Place(progress,41,548,474,5);
            details=ActionAt(42,554,241,32,15,"&Details…",delegate { ShowDetails(); },false,true);
            go=ActionAt(551,522,289,57,20,"",delegate { Launch(); },true,false);
            AcceptButton=go;
            SetMode(Array.IndexOf(args,"--retail")>=0);
            mission.Checked=Array.IndexOf(args,"--first-mission")>=0;
            ShowPage(setting || !installed,false);
            if(Array.IndexOf(args,"--repair")>=0) Status("Saved files changed. Verify your build again.",true);
            FormClosing+=delegate(object sender,FormClosingEventArgs e) {
                if (busy && e.CloseReason==CloseReason.UserClosing) {
                    e.Cancel=true; Status("Wait for setup or the game to finish.",false);
                }
            };
        }
        int S(int n) { return Math.Max(1,(int)Math.Round(n*scale)); }
        Font Face(int n,bool strong) {
            return new Font(strong ? "Segoe UI Semibold":"Segoe UI",n*scale,FontStyle.Regular,GraphicsUnit.Pixel);
        }
        void Place(Control c,int x,int y,int w,int h) {
            c.SetBounds(S(x),S(y),S(w),S(h)); Controls.Add(c);
        }
        Label Caption(int x,int y,int w,int h,int font,Color ink,bool strong) {
            Label t=new Label { AutoSize=false, UseMnemonic=false, BackColor=Theme.Surface, ForeColor=ink,
                Font=Face(font,strong), AutoEllipsis=true, TextAlign=ContentAlignment.MiddleLeft };
            Place(t,x,y,w,h);
            return t;
        }
        Command ActionAt(int x,int y,int w,int h,int font,string caption,EventHandler action,bool main,bool link) {
            Command b=new Command(main,link) { Text=caption,Font=Face(font,true) };
            b.Click+=action; Place(b,x,y,w,h);
            return b;
        }
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            if(art==null) return;
            Graphics g=e.Graphics;
            g.InterpolationMode=InterpolationMode.HighQualityBicubic;
            g.DrawImage(art,0,0,ClientSize.Width,S(Art.H));
            using(Pen p=new Pen(Theme.Accent,S(2))) g.DrawLine(p,0,S(Art.H),Width,S(Art.H));
            using(Pen p=new Pen(Theme.Edge,1)) g.DrawLine(p,S(41),S(505),S(840),S(505));
        }
        protected override void Dispose(bool disposing) {
            if (disposing && art!=null) art.Dispose();
            base.Dispose(disposing);
        }
        void SetMode(bool retail) {
            original.Selected=retail; translated.Selected=!retail;
            original.AccessibleDescription=retail ? "Selected":"Run the original x86";
            translated.AccessibleDescription=retail ? "Run translated C":"Selected";
            original.Invalidate(); translated.Invalidate();
        }
        void Status(string message,bool error) {
            footer.ForeColor=error ? Art.C(0xffab93) : Theme.Type;
            footer.Text=message;
            footer.AccessibleName=message;
        }
        void ShowPage(bool setup, bool useBuild) {
            if (setting && path!=null) { if (existing) build=path.Text; else disc=path.Text; }
            setting=setup; existing=useBuild;
            headline.Text=!setup ? "Ready to play" : existing ? "Use an existing build" :
                installed ? "Set up another copy" : "One-time setup";
            help.Text=!setup ? "Choose how to run the game. Your local build is ready." :
                existing ? "Choose a trusted work folder you built yourself. Verification runs its player." :
                "Drop your game CD folder, ISO or zipped ISO here, or browse to your copy.";
            detailLine.Text="Windows  /  "+Theme.Year+"    ·    "+Theme.Name+"    ·    Installed locally";
            change.Text=!setup ? "Change &installation" : existing ? "Use a &disc instead" : "Use an &existing build";
            back.Visible=installed && setup;
            entry.Visible=select.Visible=folder.Visible=setup;
            detailLine.Visible=!setup;
            path.Text=useBuild ? build : disc;
            path.AccessibleName=existing ? "Your trusted build folder" : "Path to the disc or image";
            go.Text=!setup ? "&Play" : existing ? "Verify && &play" : "Set up && &play";
            Status(!setup ? "Choose Play to start." : existing ? "Your disc and build files will be checked." :
                "Setup checks your disc and builds the game once.",false);
            if (setup) path.Select(); else go.Select();
        }
        void DragOn(object sender,DragEventArgs e) {
            string[] items=e.Data.GetData(DataFormats.FileDrop) as string[];
            e.Effect=!busy && items!=null && items.Length==1 ? DragDropEffects.Copy : DragDropEffects.None;
        }
        void DropOn(object sender,DragEventArgs e) {
            string[] items=e.Data.GetData(DataFormats.FileDrop) as string[];
            if (busy || items==null || items.Length!=1) return;
            string p=items[0];
            bool wasBuild=Path.GetFileName(p).Equals("baseline.exe",StringComparison.OrdinalIgnoreCase) ||
                File.Exists(Path.Combine(p,"lift.json"));
            ShowPage(true,wasBuild); path.Text=p;
        }
        void Browse() {
            using(OpenFileDialog d=new OpenFileDialog()) {
                d.Filter=existing ? "Your local player (baseline.exe)|baseline.exe" :
                    "CD images (*.iso, *.zip)|*.iso;*.zip|All files (*.*)|*.*";
                d.Title=existing ? "Find build\\baseline.exe in your trusted copy" : "Choose the Windows CD image";
                d.RestoreDirectory=true; d.CheckFileExists=true;
                if(d.ShowDialog(this)==DialogResult.OK) path.Text=d.FileName;
            }
        }
        void BrowseFolder() {
            using(FolderBrowserDialog d=new FolderBrowserDialog()) {
                d.Description=existing ? "Select the work folder containing build, data and input." :
                    "Select your CD drive or the folder containing setup and data.";
                d.ShowNewFolderButton=false;
                if (d.ShowDialog(this)==DialogResult.OK) path.Text=d.SelectedPath;
            }
        }
        void ShowDetails() {
            using(Form dialog=new Form())
            using(TextBox box=new TextBox()) {
                dialog.Text=Theme.Name+"   ·   Details";
                dialog.ClientSize=new Size(S(743),S(381));
                dialog.StartPosition=FormStartPosition.CenterParent;
                dialog.ShowIcon=false;
                box.Dock=DockStyle.Fill; box.Multiline=true; box.ReadOnly=true; box.WordWrap=true;
                box.ScrollBars=ScrollBars.Vertical;
                box.Font=Face(15,false);box.BackColor=Theme.Surface;box.ForeColor=Theme.Type;
                box.BorderStyle=BorderStyle.None;
                box.Text="Setup needs 64-bit Python 3.13, Visual Studio C++ (x86/x64), the Windows SDK, CMake and Ninja.\r\n\r\n"+
                    "It checks your original game, translates it to C with PCRecomp, then tests it. Setup may download "+
                    "the pinned toolkit and Python packages. Your game files stay on this computer.\r\n\r\n"+
                    "Use an existing build only if you trust it. Verification runs that player. Changing your installation "+
                    "keeps the previous files. Both modes use the same window, input and graphics adapters.\r\n\r\n"+
                    "Project folder\r\n"+argsHome+"\r\n\r\n"+log.ToString();
                dialog.Padding=new Padding(S(18));dialog.BackColor=Theme.Surface;
                dialog.Controls.Add(box);
                dialog.Shown+=delegate { box.SelectionStart=box.TextLength; box.ScrollToCaret(); };
                dialog.ShowDialog(this);
            }
        }
        static string Quote(string value) {
            // CommandLineToArgvW rules, including paths that end in a backslash.
            StringBuilder q=new StringBuilder("\""); int count=0;
            foreach(char c in value) {
                if(c=='\\') {count++;continue;}
                q.Append('\\',c=='"' ? count*2+1:count);q.Append(c);count=0;
            }
            return q.Append('\\',count*2).Append('"').ToString();
        }
        void ReadLine(string line) {
            if(line==null) return;
            if(line.Length>1600) line=line.Substring(0,1600);
            if (log.Length>65536) log.Remove(0,16384);
            log.AppendLine(line);
            if(line.StartsWith("LAUNCHER ERROR ")) {
                failure=line.Substring(15);
                Status(failure,true);
            } else if(line.StartsWith("LAUNCHER ")) {
                string m=line.Substring(9);
                if(m=="Setup complete") installed=true;
                if(m=="Playing") { seenPlay=true; Hide(); }
                Status(m,false);
            } else if(line.StartsWith("[" ) && line.Contains("Building C object")) {
                Status("Compiling the Windows player…",false);
            } else if(line.Contains("Linking C executable")) {
                Status("Testing the player against the original…",false);
            } else if(line.StartsWith("[test] live input enabled")) {
                log.AppendLine("The opening menu sequence finished.");
            }
        }
        void EnableControls(bool enabled) {
            busy=!enabled;
            foreach(Control c in new Control[]{entry,select,folder,go,change,translated,original,mission,back})
                c.Enabled=enabled;
            progress.Visible=busy;
        }
        void Launch() {
            if(busy) return;
            string input=path.Text.Trim().Trim('"');
            if(setting && input.Length==0) {
                Status(existing ? "Choose the work folder of your own build." : "Choose an image or disc folder first.",true);
                path.Select();return;
            }
            if(setting && !Path.IsPathRooted(input)) {
                Status("Use the full path to your file or folder.",true); path.Select();return;
            }
            StringBuilder cmd=new StringBuilder("-X utf8 -I -B -u ");
            cmd.Append(Quote(script)).Append(" --home ").Append(Quote(root)).Append(" --play");
            if (setting) cmd.Append(existing ? " --adopt " : " --prepare ").Append(Quote(input));
            if (kit!=null) cmd.Append(" --toolkit-zip ").Append(Quote(kit));
            if (mission.Checked) cmd.Append(" --first-mission");
            if (original.Selected) cmd.Append(" --retail");
            ProcessStartInfo si=new ProcessStartInfo(python,cmd.ToString()) {
                UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8 };
            si.EnvironmentVariables["PYTHONUTF8"]="1";
            failure=null;seenPlay=false;log.Clear();
            EnableControls(false);
            Status(setting ? "Checking your copy…" : "Starting the game…",false);
            Thread worker=new Thread(delegate() {
                int code=1;
                try {
                    using(Process p=new Process()) {
                        p.StartInfo=si;
                        DataReceivedEventHandler output=delegate(object obj,DataReceivedEventArgs e) {
                            if(e.Data!=null) BeginInvoke(new Action<string>(ReadLine),e.Data);
                        };
                        p.OutputDataReceived+=output;p.ErrorDataReceived+=output;
                        p.Start(); p.BeginOutputReadLine();p.BeginErrorReadLine();
                        p.WaitForExit(); code=p.ExitCode;
                    }
                } catch(Exception e) { BeginInvoke(new Action<string>(ReadLine),"LAUNCHER ERROR "+e.Message); }
                BeginInvoke(new Action<int>(Finished),code);
            });
            worker.IsBackground=true;
            worker.Start();
        }
        void Finished(int code) {
            EnableControls(true);
            if(installed && (seenPlay || code==0)) ShowPage(false,false);
            if(!Visible) { Show(); Activate(); }
            if(code!=0) {
                if(failure==null || failure.Length>58) failure="Could not finish. Open Details for the reason.";
                Status(failure,true);
                back.Visible=setting && installed;
            } else Status("Game closed. Your build is ready to use.",false);
        }
        public void SavePreview() {
            PerformLayout();
            using (Bitmap image=new Bitmap(ClientSize.Width,ClientSize.Height))
            using (Graphics g=Graphics.FromImage(image)) {
                g.Clear(BackColor);
                OnPaint(new PaintEventArgs(g,ClientRectangle));
                // Render our own controls only. Never copy any part of the desktop.
                foreach (Control c in Controls) {
                    if(!c.Visible) continue;
                    using(Bitmap b=new Bitmap(c.Width,c.Height)) {
                        c.DrawToBitmap(b,c.ClientRectangle);g.DrawImageUnscaled(b,c.Location);
                    }
                }
                using(FileStream f=new FileStream(preview,FileMode.CreateNew,FileAccess.Write))
                    image.Save(f,ImageFormat.Png);
            }
        }
        [STAThread] public static int Main(string[] args) {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if(args.Length<3) return 2;
            try {
                using(Window w=new Window(args)) {
                    if(w.Preview!=null) {
                        w.Opacity=0;w.ShowInTaskbar=false;
                        w.Shown+=delegate { w.SavePreview();w.Close(); };
                    }
                    Application.Run(w);
                }
                return 0;
            } catch(Exception e) {
                if(Array.IndexOf(args,"--preview")<0) MessageBox.Show(e.Message,Theme.Name);
                else Console.Error.WriteLine(e);
                return 1;
            }
        }
    }
}
