program colorcheck;
{$mode objfpc}{$H+}{$codepage utf8}
uses SysUtils, Graphics;
function ColorToHex2(AColor: TColor): string;
var C: LongInt;
begin C := ColorToRGB(AColor); Result := Format('#%.2x%.2x%.2x', [C and $FF, (C shr 8) and $FF, (C shr 16) and $FF]); end;
var D: TColor;
begin
  D := $00E8F1F8;
  WriteLn('orig=', IntToHex(D,8));
  WriteLn('hex=', ColorToHex2(D));
  D := RGBToColor($E8, $F1, $F8);
  WriteLn('back=', IntToHex(D,8), ' same=', D = $00E8F1F8);
end.
