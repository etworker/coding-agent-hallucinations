program colorcheck3;
{$mode objfpc}{$H+}{$codepage utf8}
uses SysUtils, Graphics, LCLIntf, uLanBoxData, uLanBoxMain;
var D, E: TResumeData;
    S: TResumeStore;
    Msg: string;
begin
  D.Name := 'n'; D.Age := 'a'; D.Location := 'l'; D.Intro := 'i';
  D.BackColor := $00E8F1F8;
  WriteLn('orig=', IntToHex(D.BackColor,8), ' rgb=', ColorToRGB(D.BackColor));
  D.BackColor := ResumeBackColorFromName(ResumeBackColorName(D.BackColor), clWhite);
  WriteLn('back=', IntToHex(D.BackColor,8), ' rgb=', ColorToRGB(D.BackColor),
    ' same=', D.BackColor = $00E8F1F8);
  S := TResumeStore.Create('D:\work\Code\FPC\LanBox\tmpcheck\data');
  try
    D.BackColor := $00E8F1F8;
    if S.Save(D, Msg) then WriteLn('save ok ', Msg, ' file=', S.FileName)
    else WriteLn('save fail ', Msg);
    E.BackColor := $00FFFFFF;
    WriteLn('load=', S.Load(E));
    WriteLn('loaded=', IntToHex(E.BackColor,8), ' rgb=', ColorToRGB(E.BackColor),
      ' same=', E.BackColor = D.BackColor, ' rgbsame=',
      ColorToRGB(E.BackColor) = ColorToRGB(D.BackColor));
    WriteLn('path same=', S.FileName = 'D:\work\Code\FPC\LanBox\tmpcheck\data\Resume.json');
  finally
    S.Free;
  end;
end.
