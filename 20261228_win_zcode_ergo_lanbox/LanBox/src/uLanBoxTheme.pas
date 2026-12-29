unit uLanBoxTheme;

{$mode objfpc}{$H+}{$codepage utf8}

interface

uses
  Classes, SysUtils, Forms, Controls, Graphics, StdCtrls, ExtCtrls;

type
  TLanBoxPalette = record
    Dark: Boolean;
    WindowBg: TColor;
    PanelBg: TColor;
    EditBg: TColor;
    Text: TColor;
    MutedText: TColor;
    Border: TColor;
    SelectionBg: TColor;
    Accent: TColor;
    ScrollTrack: TColor;
    ScrollThumb: TColor;
    ScrollThumbHot: TColor;
  end;

function LanBoxPalette(ADark: Boolean): TLanBoxPalette;
function SystemPrefersDark: Boolean;
procedure ApplyLanBoxTheme(AForm: TForm; const P: TLanBoxPalette);

implementation

{$IFDEF WINDOWS}
uses
  Registry, Windows;
{$ENDIF}

function SystemPrefersDark: Boolean;
{$IFDEF WINDOWS}
var
  Reg: TRegistry;
  V: Integer;
{$ENDIF}
begin
  Result := False;
  {$IFDEF WINDOWS}
  Reg := TRegistry.Create;
  try
    Reg.RootKey := HKEY_CURRENT_USER;
    if Reg.OpenKeyReadOnly(
      'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') then
    begin
      if Reg.ValueExists('AppsUseLightTheme') then
      begin
        V := Reg.ReadInteger('AppsUseLightTheme');
        Result := V = 0;
      end;
    end;
  finally
    Reg.Free;
  end;
  {$ENDIF}
end;

function LanBoxPalette(ADark: Boolean): TLanBoxPalette;
begin
  Result.Dark := ADark;
  if ADark then
  begin
    Result.WindowBg := $00202020;
    Result.PanelBg := $00282828;
    Result.EditBg := $00303030;
    Result.Text := $00F0F0F0;
    Result.MutedText := $009A9A9A;
    Result.Border := $00404040;
    Result.SelectionBg := $003A3A3A;
    Result.Accent := $004A90D9;
    Result.ScrollTrack := $002A2A2A;
    Result.ScrollThumb := $005A5A5A;
    Result.ScrollThumbHot := $00787878;
  end
  else
  begin
    Result.WindowBg := $00F6F6F6;
    Result.PanelBg := $00FFFFFF;
    Result.EditBg := $00FFFFFF;
    Result.Text := $00202020;
    Result.MutedText := $00787878;
    Result.Border := $00D8D8D8;
    Result.SelectionBg := $00E8EEF5;
    Result.Accent := $002F6FA3;
    Result.ScrollTrack := $00EFEFEF;
    Result.ScrollThumb := $00C8C8C8;
    Result.ScrollThumbHot := $00A8A8A8;
  end;
end;

procedure ApplyLanBoxTheme(AForm: TForm; const P: TLanBoxPalette);
begin
  AForm.Color := P.WindowBg;
  AForm.Font.Color := P.Text;
  AForm.Font.Name := 'Microsoft YaHei UI';
  AForm.Font.Size := 10;
end;

end.