unit uLanBoxTools;

{$mode objfpc}{$H+}{$codepage utf8}

interface

uses
  Classes, SysUtils;

type
  TLanBoxToolId = (ltNone, ltResume);
  TLanBoxTool = record
    Id: TLanBoxToolId;
    Title: string;
    Subtitle: string;
    Keywords: string;
    Pinyin: string;
    Initials: string;
    Visible: Boolean;
  end;
  TLanBoxToolArray = array of TLanBoxTool;

function LanBoxTools: TLanBoxToolArray;
function SearchLanBoxTools(const AQuery: string): TLanBoxToolArray;

implementation

function MakeTool(AId: TLanBoxToolId; const ATitle, ASubtitle, AKeywords,
  APinyin, AInitials: string; AVisible: Boolean): TLanBoxTool;
begin
  Result.Id := AId;
  Result.Title := ATitle;
  Result.Subtitle := ASubtitle;
  Result.Keywords := AKeywords;
  Result.Pinyin := APinyin;
  Result.Initials := AInitials;
  Result.Visible := AVisible;
end;

function LanBoxTools: TLanBoxToolArray;
begin
  SetLength(Result, 2);
  Result[0] := MakeTool(ltResume, '简历生成器', '填写信息，实时预览并自动保存',
    '简历 生成器 履历 个人资料 resume cv', 'jianli shengchengqi jianlicheng',
    'jl scq jianli', True);
  { 第一轮不展示函数计算器；保留注册位，后续独立工具接入。 }
  Result[1] := MakeTool(ltNone, '函数计算器', '暂未开放', '函数 计算器 calc',
    'hanshu jisuanqi', 'hs jsq', False);
end;

function SearchLanBoxTools(const AQuery: string): TLanBoxToolArray;
var
  All: TLanBoxToolArray;
  Q, Hay: string;
  I, N: Integer;
begin
  All := LanBoxTools;
  Q := LowerCase(Trim(AQuery));
  SetLength(Result, Length(All));
  N := 0;
  for I := 0 to High(All) do
  begin
    if not All[I].Visible then Continue;
    if Q = '' then
    begin
      Result[N] := All[I];
      Inc(N);
      Continue;
    end;
    Hay := LowerCase(All[I].Title + ' ' + All[I].Subtitle + ' ' +
      All[I].Keywords + ' ' + All[I].Pinyin + ' ' + All[I].Initials);
    if Pos(Q, Hay) > 0 then
    begin
      Result[N] := All[I];
      Inc(N);
    end;
  end;
  SetLength(Result, N);
end;

end.