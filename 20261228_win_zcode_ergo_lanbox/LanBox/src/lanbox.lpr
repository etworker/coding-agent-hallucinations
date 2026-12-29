program lanbox;

{$mode objfpc}{$H+}{$codepage utf8}

uses
  Interfaces,
  Forms,
  SysUtils,
  Classes,
  uLanBoxMain in 'uLanBoxMain.pas',
  uLanBoxTheme in 'uLanBoxTheme.pas',
  uLanBoxData in 'uLanBoxData.pas',
  uLanBoxTools in 'uLanBoxTools.pas';

{$R *.res}

type
  TCrashLogger = class
    procedure HandleException(Sender: TObject; E: Exception);
  end;

procedure TCrashLogger.HandleException(Sender: TObject; E: Exception);
var
  F: Text;
begin
  AssignFile(F, ExtractFilePath(ParamStr(0)) + 'lanbox_crash.log');
  Rewrite(F);
  WriteLn(F, 'Unhandled: ', E.ClassName, ': ', E.Message);
  CloseFile(F);
end;

var
  Logger: TCrashLogger;

begin
  Application.Title := 'LanBox';
  Application.Initialize;
  Logger := TCrashLogger.Create;
  Application.OnException := @Logger.HandleException;
  try
    Application.CreateForm(TMainForm, MainForm);
    Application.Run;
  except
    on E: Exception do
    begin
      Logger.HandleException(nil, E);
      Halt(1);
    end;
    on E: TObject do
    begin
      Logger.HandleException(nil, Exception(E));
      Halt(2);
    end;
  end;
  Logger.Free;
end.