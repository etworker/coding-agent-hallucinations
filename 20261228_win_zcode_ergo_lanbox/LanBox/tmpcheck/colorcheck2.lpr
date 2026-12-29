program colorcheck2;
{$mode objfpc}{$H+}{$codepage utf8}
uses SysUtils, Graphics, LCLIntf, uLanBoxData;
var D: TColor;
begin
  D := $00E8F1F8;
  D := ResumeBackColorFromName(ResumeBackColorName(D), clWhite);
  WriteLn('orig=00E8F1F8');
  WriteLn('back=', IntToHex(D,8));
  WriteLn('rgb orig=', ColorToRGB($00E8F1F8), ' back=', ColorToRGB(D), ' same=', ColorToRGB(D)=ColorToRGB($00E8F1F8));
end.
