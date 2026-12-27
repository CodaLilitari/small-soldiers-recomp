// SPDX-License-Identifier: MIT
// All poster art is drawn here. The launcher never needs a game's assets to open.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;

namespace Recomp {
    static class Theme {
        public const string Name = "Small Soldiers", Mission = "Townhouse of Trouble", Year = "1998";
        public static readonly Color Accent = Art.C(0xffbd40), Surface = Art.C(0x1a2124),
            Edge = Art.C(0x4f6265), Type = Art.C(0xfff9eb), Sub = Art.C(0xbbced0);
    }

    static class Art {
        public const int W = 880, H = 234;
        public static Color C(int rgb) { return Color.FromArgb(unchecked((int)0xff000000) | rgb); }
        static Color A(int opacity, int rgb) { return Color.FromArgb(opacity, C(rgb)); }
        static Brush Fade(int y, int height, int from, int to) {
            return new LinearGradientBrush(new Rectangle(0,y,W,height),C(from),C(to),90f);
        }
        static void Line(Graphics g, Color c, float w, float x, float y, float a, float b) {
            using (Pen pen = new Pen(c, w)) g.DrawLine(pen,x,y,a,b);
        }
        static void Rect(Graphics g, Color c, float x, float y, float w, float h) {
            using (Brush b = new SolidBrush(c)) g.FillRectangle(b,x,y,w,h);
        }
        static void Disk(Graphics g, Color c, float x, float y, float w, float h) {
            using (Brush b = new SolidBrush(c)) g.FillEllipse(b,x,y,w,h);
        }
        static PointF[] Points(float[] xy) {
            PointF[] p = new PointF[xy.Length/2];
            for (int i=0; i<p.Length; ++i) p[i]=new PointF(xy[i*2],xy[i*2+1]);
            return p;
        }
        static void Poly(Graphics g, Color c, params float[] xy) {
            using (Brush b = new SolidBrush(c)) g.FillPolygon(b,Points(xy));
        }
        static void TextMark(Graphics g, string text, RectangleF box, string face,
                             int top, int bottom, float stroke, int ink, float slant) {
            using (Font f = new Font(face,72,FontStyle.Regular,GraphicsUnit.Pixel))
            using (GraphicsPath p = new GraphicsPath()) {
                p.AddString(text,f.FontFamily,0,f.Size,PointF.Empty,StringFormat.GenericTypographic);
                RectangleF r=p.GetBounds();
                float sx=box.Width/r.Width, sy=box.Height/r.Height;
                using (Matrix m=new Matrix(sx,0,-slant*sy,sy,box.X-sx*r.X+slant*sy*r.Bottom,box.Y-sy*r.Y))
                    p.Transform(m);
                using (Pen pen=new Pen(C(ink),stroke))
                using (Brush fill=new LinearGradientBrush(box,C(top),C(bottom),90f)) {
                    pen.LineJoin=LineJoin.Round;
                    if (stroke>0) {
                        GraphicsState offset=g.Save();
                        g.TranslateTransform(2,4);
                        g.DrawPath(pen,p);
                        using (Brush bg=new SolidBrush(C(ink))) g.FillPath(bg,p);
                        g.Restore(offset);
                        g.DrawPath(pen,p);
                    }
                    g.FillPath(fill,p);
                }
            }
        }
        static void Shade(Graphics g, int rgb, int width) {
            using (Brush b=new LinearGradientBrush(new Rectangle(0,0,width,H),A(244,rgb),A(0,rgb),0f))
                g.FillRectangle(b,0,0,width,H);
        }
        static void Grain(Bitmap img) {
            Rectangle r=new Rectangle(0,0,img.Width,img.Height);
            BitmapData data=img.LockBits(r,ImageLockMode.ReadWrite,PixelFormat.Format32bppArgb);
            try {
                byte[] buf=new byte[data.Stride*img.Height];
                Marshal.Copy(data.Scan0,buf,0,buf.Length);
                Random rnd=new Random(83);
                for (int i=0;i<buf.Length;i+=4) {
                    int delta=rnd.Next(-10,11);
                    for (int k=0;k<3;k++) buf[i+k]=(byte)Math.Max(0,Math.Min(255,buf[i+k]+delta));
                }
                Marshal.Copy(buf,0,data.Scan0,buf.Length);
            } finally { img.UnlockBits(data); }
        }

        public static Bitmap Poster() {
            Bitmap image=new Bitmap(W*2,H*2);
            using (Graphics g=Graphics.FromImage(image)) {
                g.ScaleTransform(2,2);
                g.SmoothingMode=SmoothingMode.AntiAlias;
                g.PixelOffsetMode=PixelOffsetMode.HighQuality;
                Soldiers(g);
            }
            Grain(image);
            return image;
        }
        static void Block(Graphics g, int x, int y, int n, int rgb, string letter) {
            var state=g.Save();
            g.TranslateTransform(x,y);g.RotateTransform(-4);
            Rect(g,C(0x834733),0,0,n,n);
            Poly(g,C(0x593733),n,0,n+18,-14,n+18,n-14,n,n);
            Poly(g,C(0xffcc77),0,0,18,-14,n+18,-14,n,0);
            Rect(g,C(0xe89c56),1,1,n-3,n-3);
            Rect(g,C(rgb),4,4,n-9,n-9);
            Rect(g,C(0xedb672),9,9,n-19,n-19);
            TextMark(g,letter,new RectangleF(n*.26f,n*.23f,n*.47f,n*.54f),"Arial Black",rgb,rgb,0,0,0);
            g.Restore(state);
        }
        static void Chopper(Graphics g, int x, int y, float scale) {
            var st=g.Save(); g.TranslateTransform(x,y);g.RotateTransform(-9);g.ScaleTransform(scale,scale);
            Color hull=C(0x192b2a), line=C(0x101c21), edge=C(0x5e6543), trim=C(0x949055);
            Poly(g,hull,24,-10,137,-18,145,-47,153,-45,149,-11,135,-4,38,9);
            Poly(g,edge,46,-8,135,-18,137,-15,73,-6);
            Line(g,hull,2,133,-39,160,-6);
            Line(g,hull,2,130,-12,160,-33);
            Disk(g,line,140,-26,7,7);
            Disk(g,hull,-53,-21,106,58);
            Poly(g,hull,-93,12,-69,-6,-44,-17,11,-16,50,3,34,30,-27,38,-80,32,-96,22);
            Poly(g,edge,-95,11,-62,-13,-36,-21,15,-21,35,-12,27,6,-95,19);
            Poly(g,trim,-84,5,-53,-16,-13,-22,21,-21,14,-17,-37,-15);
            Poly(g,C(0xe6ae60),-82,8,-62,-8,-51,-11,-57,6);
            Poly(g,C(0xc68b49),-53,5,-46,-12,-23,-13,-25,1);
            Poly(g,C(0xd8a15c),-20,1,-18,-13,-4,-14,-4,0);
            Rect(g,line,0,-14,26,35);Rect(g,C(0xc5763b),4,-12,18,19);
            Rect(g,hull,3,-9,8,31); Disk(g,hull,9,-6,7,9);
            Disk(g,hull,-39,-32,73,15);
            for (int i=0;i<5;i++) Line(g,edge,2,-22+i*5,-29,-25+i*5,-23);
            Rect(g,line,-13,-44,5,17);
            Disk(g,hull,-22,-47,23,7);
            Line(g,line,3,-174,-53,154,-34);
            Line(g,hull,2,-152,-32,125,-55);
            for (int k=0;k<2;k++){
                float xx=-56+k*76;
                Line(g,line,3,xx,27,xx+1,47);Line(g,line,2,xx,29,xx+15,46);
                Disk(g,line,xx-6,40,15,15);Disk(g,edge,xx-2,44,7,7);
            }
            Line(g,line,3,-86,37,-104,48);Disk(g,C(0xffec96),-82,25,7,4);
            Disk(g,C(0xff562c),149,-50,4,4);
            g.Restore(st);
        }
        static void Toy(Graphics g, float x, float y, float k) {
            GraphicsState s=g.Save();
            g.TranslateTransform(x,y);g.ScaleTransform(k,k);
            Color shadow=C(0x091a1c), main=C(0x354936), mid=C(0x6e773e), rim=C(0xb4a850);
            Disk(g,shadow,-49,-5,96,12);Disk(g,mid,-48,-8,93,10);Disk(g,main,-46,-7,88,8);
            Poly(g,shadow,-25,-7,-17,-37,-21,-54,-10,-84,29,-73,20,-52,38,-22,35,-6,16,-8,-1,-38,-11,-8);
            Poly(g,main,-25,-8,-21,-39,-20,-58,-11,-66,14,-58,-1,-45,-12,-7,-35,-6);
            Poly(g,mid,-22,-36,-24,-16,-17,-29,-14,-8,-10,-9,-6,-41,0,-51,8,-51,-6,-63,-15,-61);
            Poly(g,rim,-26,-10,-22,-37,-23,-56,-16,-63,-11,-60,-19,-49,-18,-36);
            Poly(g,main,9,-61,22,-56,31,-30,36,-14,26,-14,13,-37,4,-41);
            Poly(g,mid,9,-53,26,-22,20,-23,4,-42);
            Poly(g,shadow,-25,-13,-40,-6,-38,-2,-12,-2,-11,-10);
            Poly(g,main,-25,-11,-38,-7,-36,-5,-19,-5);
            Rect(g,shadow,18,-11,22,9);
            Poly(g,shadow,-16,-114,7,-115,27,-104,25,-65,16,-56,-17,-59,-21,-81);
            Poly(g,main,-19,-111,0,-115,21,-104,9,-63,-13,-64,-20,-92);
            for(int i=0;i<4;i++){
                int a=-23+i*10;
                Rect(g,shadow,a,-74,10,15);
                Rect(g,mid,a,-73,7,12);
                Rect(g,rim,a,-73,7,3);
            }
            Poly(g,mid,11,-111,28,-109,35,-82,21,-71,14,-85);
            Poly(g,shadow,21,-104,32,-97,35,-83,23,-80);
            Poly(g,rim,18,-108,27,-109,34,-102,23,-102);
            Poly(g,main,-24,-144,0,-145,5,-127,1,-119,9,-107,-13,-104,-18,-112,-28,-114,-27,-123,-31,-125);
            Poly(g,mid,-24,-140,-10,-136,-17,-127,-24,-123,-24,-118,-17,-114,-25,-113,-30,-125);
            Disk(g,shadow,-35,-157,46,32);Disk(g,mid,-35,-159,46,32);
            Disk(g,main,-28,-158,40,28);
            Poly(g,shadow,-40,-133,-23,-138,13,-137,15,-130,-37,-128);
            Poly(g,rim,-40,-133,-29,-138,-8,-138,-35,-132);
            Line(g,rim,1.6f,-31,-152,-21,-157);
            Poly(g,main,-18,-113,-37,-82,-51,-101,-59,-96,-45,-71,-33,-70,-8,-91);
            // A stamped toy rifle angled down across the body.
            Poly(g,shadow,-91,-82,-58,-93,-19,-109,8,-107,7,-93,-16,-95,-39,-86,-37,-73,-47,-72,-51,-83,-84,-78);
            Line(g,rim,2,-85,-82,-20,-106);
            Line(g,shadow,4,-99,-76,-72,-85);
            Line(g,shadow,2,-86,-80,-88,-89);
            Disk(g,mid,-62,-97,14,16);
            Poly(g,shadow,-19,-100,-13,-90,11,-79,22,-89,11,-108,4,-108,3,-96,-21,-103);
            Poly(g,mid,-27,-99,-28,-92,9,-81,16,-86,4,-110,-4,-107,1,-93);
            Poly(g,main,-27,-94,5,-92,0,-102,15,-94,12,-84,-16,-92);
            Line(g,rim,1.6f,-26,-99,-1,-94);
            g.Restore(s);
        }
        static void Soldiers(Graphics g) {
            using(Brush sky=Fade(0,H+1,0x1e4355,0xf3b962)) g.FillRectangle(sky,0,0,W,H);
            Random r=new Random(771);
            // A bedroom window, block fort, toy helicopter and moulded plastic infantry.
            for(int i=0;i<16;i++) {
                int x=r.Next(W), y=r.Next(65,180);
                Rect(g,A(106,0x3b5761),x,y,38,201-y);
                for(int m=0;m<4;m++) Rect(g,A(130,0xffca6f),x+r.Next(6,36),y+r.Next(4,34),5,7);
            }
            Rect(g,C(0x25353b),356,0,21,192);
            Rect(g,C(0x25353b),0,41,W,9);
            Rect(g,C(0x25353b),753,0,13,191);
            for(int i=0;i<7;i++) {
                int y=i*23-12;
                Rect(g,A(113,0x1d3643),365,y,W-365,6);
                Line(g,A(95,0xb4dbdc),1,370,y+7,W,y+7);
            }
            for(int j=233;j>1;j-=4) Disk(g,A(10,0xffac3b),626-j,115-j,2*j,2*j);
            for(int i=0;i<6;i++)
                Poly(g,A(24,0xffd691),537+i*52,0,561+i*52,0,447+i*35,199,353+i*35,199);
            Rect(g,C(0x18282a),0,176,W,H-176);
            Poly(g,C(0xa66637),240,176,880,176,880,231,130,240);
            for(int i=0;i<190;i++) Rect(g,A(r.Next(20,123),i%2==1?0x47271e:0xfdb360),
                                      r.Next(330,W),r.Next(176,H),r.Next(4,98),1);
            Poly(g,A(64,0xffe6a3),426,78,441,75,584,185,474,185);
            Chopper(g,493,58,.69f);
            Block(g,794,45,81,0x943c25,"C");Block(g,716,104,96,0x224a59,"B");
            Block(g,786,132,84,0x973425,"A");
            Block(g,312,129,61,0x95512a,"B");
            Disk(g,A(140,0x232722),392,194,195,10);
            Disk(g,A(160,0x171919),544,209,258,13);
            Toy(g,457,194,.47f);Toy(g,547,200,.67f);Toy(g,678,211,1.13f);
            for(int i=0;i<124;i++) Disk(g,A(r.Next(60,219),0xffdb8c),r.Next(399,819),r.Next(3,185),1.4f,1.4f);
            var st=g.Save();
            g.TranslateTransform(628,246);g.RotateTransform(-8);
            Rect(g,C(0xe8a64e),0,0,377,22);
            for(int j=0;j<75;j++) Rect(g,C(0x472f20),j*5,0,1,j%6==0?13:6);
            g.Restore(st);
            Shade(g,0x111b20,498);
            using (Brush b=new SolidBrush(A(133,0x0b1720)))
                g.FillPolygon(b,Points(new float[]{0,0,398,0,332,234,0,234}));
            for(int i=-1;i<10;i++)
                Poly(g,C(0xbb762e),0,i*31,14,i*31-14,14,i*31+1,0,i*31+15);
            TextMark(g,"SMALL",new RectangleF(63,26,221,57),"Impact",0xfff8da,0xffbc50,8,0x111a1c,.13f);
            TextMark(g,"SOLDIERS",new RectangleF(42,91,311,72),"Impact",0xffc951,0xef7024,8,0x111a1c,.13f);
            TextMark(g,"S Q U A D   C O M M A N D E R",new RectangleF(51,181,267,13),
                     "Arial Black",0xfff4df,0xffd590,0,0,0);
        }
    }
}
