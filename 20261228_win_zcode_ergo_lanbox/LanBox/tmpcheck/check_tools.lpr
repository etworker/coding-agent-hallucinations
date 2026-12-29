program check_tools;
{$mode objfpc}{$H+}{$codepage utf8}
uses SysUtils, uLanBoxTools;
var A: TLanBoxToolArray; I: Integer;
begin
  A := LanBoxTools;
  WriteLn('all=', Length(A));
  for I := 0 to High(A) do WriteLn(A[I].Title, ' visible=', A[I].Visible, ' py=', A[I].Pinyin);
  A := SearchLanBoxTools('jianli');
  WriteLn('jianli=', Length(A));
  A := SearchLanBoxTools('jl');
  WriteLn('jl=', Length(A));
  A := SearchLanBoxTools('');
  WriteLn('empty=', Length(A));
end.
