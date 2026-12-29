unit uLanBoxData;

{$mode objfpc}{$H+}{$codepage utf8}

interface

uses
  Classes, SysUtils, Graphics, fpjson;

type
  TResumeData = record
    Name: string;
    Age: string;
    Location: string;
    Intro: string;
    BackColor: TColor;
  end;

  TResumeStore = class
  private
    FDirectory: string;
    FFileName: string;
    FDirty: Boolean;
    FLastSaved: TDateTime;
    function AllocateFileName: string;
    function LoadInto(var D: TResumeData): Boolean;
  public
    constructor Create(const ADirectory: string);
    function Complete(const D: TResumeData): Boolean;
    function Save(const D: TResumeData; out AMessage: string): Boolean;
    function Load(out D: TResumeData): Boolean;
    property Directory: string read FDirectory;
    property FileName: string read FFileName;
    property Dirty: Boolean read FDirty write FDirty;
    property LastSaved: TDateTime read FLastSaved;
  end;

function ResumeBackColorName(AColor: TColor): string;
function ResumeBackColorFromName(const AName: string; ADefault: TColor): TColor;

implementation

uses
  jsonparser;

function ColorToHex(AColor: TColor): string;
var
  C: LongInt;
begin
  C := ColorToRGB(AColor);
  { TColor is $00BBGGRR. Store the same order explicitly so the preview
    and the JSON round-trip use identical bytes. }
  Result := Format('#%.2x%.2x%.2x', [C and $FF, (C shr 8) and $FF,
    (C shr 16) and $FF]);
end;

function HexToColor(const S: string; ADefault: TColor): TColor;
var
  V: LongInt;
  Code: Integer;
  H: string;
begin
  Result := ADefault;
  H := Trim(S);
  if (H = '') or (H[1] <> '#') or (Length(H) <> 7) then Exit;
  Val('$' + Copy(H, 2, 6), V, Code);
  if Code <> 0 then Exit;
  { File is #RRGGBB; TColor is $00BBGGRR. }
  Result := RGBToColor((V shr 16) and $FF, (V shr 8) and $FF, V and $FF);
end;

function ResumeBackColorName(AColor: TColor): string;
begin
  Result := ColorToHex(AColor);
end;

function ResumeBackColorFromName(const AName: string; ADefault: TColor): TColor;
begin
  Result := HexToColor(AName, ADefault);
end;

constructor TResumeStore.Create(const ADirectory: string);
begin
  inherited Create;
  FDirectory := ADirectory;
  ForceDirectories(FDirectory);
  FDirty := False;
  FLastSaved := 0;
  FFileName := AllocateFileName;
end;

function TResumeStore.AllocateFileName: string;
var
  N: Integer;
  Candidate: string;
begin
  N := 1;
  while True do
  begin
    if N = 1 then
      Candidate := 'Resume.json'
    else
      Candidate := 'Resume ' + IntToStr(N) + '.json';
    if not FileExists(IncludeTrailingPathDelimiter(FDirectory) + Candidate) then
      Exit(IncludeTrailingPathDelimiter(FDirectory) + Candidate);
    Inc(N);
  end;
end;

function TResumeStore.LoadInto(var D: TResumeData): Boolean;
var
  Parser: TJSONParser;
  Obj: TJSONObject;
  SL: TStringList;
  S: string;
  V: TJSONData;
begin
  Result := False;
  if not FileExists(FFileName) then Exit;
  SL := TStringList.Create;
  try
    SL.LoadFromFile(FFileName);
    Parser := TJSONParser.Create(SL.Text);
    try
      Obj := Parser.Parse as TJSONObject;
      if Obj = nil then Exit;
      D.Name := Obj.Get('name', D.Name);
      D.Age := Obj.Get('age', D.Age);
      D.Location := Obj.Get('location', D.Location);
      D.Intro := Obj.Get('intro', D.Intro);
      V := Obj.Find('background_color');
      if V <> nil then
      begin
        S := V.AsString;
        D.BackColor := ResumeBackColorFromName(S, D.BackColor);
      end;
      Result := True;
    finally
      Parser.Free;
    end;
  except
    Result := False;
  end;
  SL.Free;
end;

function TResumeStore.Load(out D: TResumeData): Boolean;
begin
  Result := LoadInto(D);
end;

function TResumeStore.Complete(const D: TResumeData): Boolean;
begin
  Result := (Trim(D.Name) <> '') and (Trim(D.Age) <> '') and
    (Trim(D.Location) <> '') and (Trim(D.Intro) <> '');
end;

function TResumeStore.Save(const D: TResumeData; out AMessage: string): Boolean;
var
  Obj: TJSONObject;
  SL: TStringList;
  Tmp: string;
begin
  Result := False;
  if not Complete(D) then
  begin
    AMessage := '还有必填项没填，暂不保存';
    Exit;
  end;
  Obj := TJSONObject.Create;
  SL := TStringList.Create;
  try
    try
      Obj.Add('name', D.Name);
      Obj.Add('age', D.Age);
      Obj.Add('location', D.Location);
      Obj.Add('intro', D.Intro);
      Obj.Add('background_color', ResumeBackColorName(D.BackColor));
      Obj.Add('updated_at', FormatDateTime('yyyy-mm-dd"T"hh:nn:ss', Now));
      SL.Text := Obj.FormatJSON;
      Tmp := FFileName + '.tmp';
      SL.SaveToFile(Tmp);
      if FileExists(FFileName) and not DeleteFile(FFileName) then
      begin
        AMessage := '保存失败：目标文件被占用';
        Exit;
      end;
      if not RenameFile(Tmp, FFileName) then
      begin
        AMessage := '保存失败：无法替换旧文件';
        Exit;
      end;
      FDirty := False;
      FLastSaved := Now;
      AMessage := '已保存 ' + FormatDateTime('hh:nn:ss', FLastSaved);
      Result := True;
    except
      on E: Exception do
      begin
        if FileExists(Tmp) then DeleteFile(Tmp);
        AMessage := '保存失败：' + E.Message;
      end;
    end;
  finally
    SL.Free;
    Obj.Free;
  end;
end;

end.