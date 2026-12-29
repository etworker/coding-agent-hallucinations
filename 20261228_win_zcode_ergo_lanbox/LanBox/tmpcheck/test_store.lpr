program test_store;
{$mode objfpc}{$H+}{$codepage utf8}
uses SysUtils, Classes, Graphics, uLanBoxData;
var
  D, E: TResumeData;
  S: TResumeStore;
  Msg: string;
begin
  D.Name := '张三'; D.Age := '28'; D.Location := '杭州';
  D.Intro := '介绍'; D.BackColor := $00E8F1F8;
  S := TResumeStore.Create('D:\work\Code\FPC\LanBox\tmpcheck\data');
  try
    WriteLn('save=', S.Save(D, Msg), ' msg=', Msg);
    WriteLn('name=', ResumeBackColorName(D.BackColor));
    E.BackColor := clWhite;
    WriteLn('load=', S.Load(E));
    WriteLn('orig=', IntToHex(D.BackColor, 8), ' loaded=', IntToHex(E.BackColor, 8));
    WriteLn('rgb_orig=', ColorToRGB(D.BackColor), ' rgb_loaded=', ColorToRGB(E.BackColor));
  finally
    S.Free;
  end;
end.
