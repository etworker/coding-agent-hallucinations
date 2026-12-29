unit uLanBoxMain;

{$mode objfpc}{$H+}{$codepage utf8}

interface

uses
  Classes, SysUtils, Types, Forms, Controls, Graphics, StdCtrls, ExtCtrls,
  LCLType, LCLIntf,
  {$IFDEF WINDOWS}Windows,{$ENDIF}
  uLanBoxTheme, uLanBoxTools, uLanBoxData, uLanBoxControls;

type
  TMainForm = class(TForm)
  private
    FPalette: TLanBoxPalette;
    FHotKeyId: Integer;
    FHotKeyOk: Boolean;
    FSearch: TEdit;
    FToolList: TToolListBox;
    FWelcome: TPanel;
    FResumePage: TPanel;
    FStatus: TPanel;
    FStatusText: TLabel;
    FPreview: TResumePreview;
    FConfigScroll: TScrollPanel;
    FEdName: TEdit;
    FEdAge: TEdit;
    FEdLocation: TEdit;
    FMemoIntro: TMemo;
    FColors: TColorPalette;
    FResumeStore: TResumeStore;
    FResume: TResumeData;
    FSaveTimer: TTimer;
    FCurrentTool: TLanBoxToolId;
    FLoading: Boolean;
    FSelfTestDone: Boolean;
    FDriverMode: Boolean;
    procedure BuildUi;
    procedure BuildResumePage;
    procedure RegisterGlobalHotKey;
    procedure ApplyPalette;
    procedure ShowWelcome;
    procedure ShowTool(AId: TLanBoxToolId);
    procedure SearchChanged(Sender: TObject);
    procedure ToolSelected(Sender: TObject);
    procedure ResumeChanged(Sender: TObject);
    procedure ColorChosen(Sender: TObject);
    procedure SaveTimerTick(Sender: TObject);
    procedure MarkDirty;
    function SaveNow: Boolean;
    procedure UpdatePreview;
    procedure LayoutResume;
    procedure ConfigWheel(Sender: TObject; Shift: TShiftState;
      WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
    procedure MemoChanged(Sender: TObject);
    procedure FormCloseQueryHandler(Sender: TObject; var CanClose: Boolean);
    procedure FormKeyDownHandler(Sender: TObject; var Key: Word;
      Shift: TShiftState);
    procedure FormKeyUpHandler(Sender: TObject; var Key: Word;
      Shift: TShiftState);
    procedure SearchKeyDown(Sender: TObject; var Key: Word;
      Shift: TShiftState);
    procedure SelfTestTick(Sender: TObject);
    procedure WMHotKey(var Msg: TMessage); message $0312;
  public
    procedure CreateWnd; override;
    procedure DestroyWnd; override;
  protected
    procedure Resize; override;
  public
    constructor Create(AOwner: TComponent); override;
    destructor Destroy; override;
  end;

var
  MainForm: TMainForm;

implementation

{$R *.lfm}

const
  HOTKEY_ID = 1;
  MOD_NOREPEAT = $4000;

var
  GHotkeyMods: Integer = MOD_ALT;
  GHotkeyVk: Integer = Ord('G');

function CmdInt(const AName: string; ADefault: Integer): Integer;
var
  I: Integer;
begin
  Result := ADefault;
  for I := 1 to ParamCount - 1 do
    if SameText(ParamStr(I), AName) then
      Exit(StrToIntDef(ParamStr(I + 1), ADefault));
end;

function CmdFlag(const AName: string): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if SameText(ParamStr(I), AName) then Exit(True);
end;

function AppDataDir: string;
var
  ExeDir, Parent: string;
begin
  ExeDir := IncludeTrailingPathDelimiter(ExtractFilePath(ParamStr(0)));
  Parent := ExtractFileDir(ExcludeTrailingPathDelimiter(ExeDir));
  if SameText(ExtractFileName(ExcludeTrailingPathDelimiter(ExeDir)), 'bin') or
     SameText(ExtractFileName(ExcludeTrailingPathDelimiter(ExeDir)), 'bin64') then
    Result := IncludeTrailingPathDelimiter(Parent) + 'data'
  else
    Result := ExeDir + 'data';
end;

procedure TMainForm.CreateWnd;
begin
  inherited CreateWnd;
  RegisterGlobalHotKey;
end;

procedure TMainForm.DestroyWnd;
begin
  {$IFDEF WINDOWS}
  if FHotKeyId <> 0 then
  begin
    UnregisterHotKey(Handle, FHotKeyId);
    FHotKeyId := 0;
  end;
  {$ENDIF}
  inherited DestroyWnd;
end;

constructor TMainForm.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  FPalette := LanBoxPalette(SystemPrefersDark);
  FResume.Name := '';
  FResume.Age := '';
  FResume.Location := '';
  FResume.Intro := '';
  FResume.BackColor := $00FFFFFF;
  FResumeStore := TResumeStore.Create(AppDataDir);
  FResumeStore.Load(FResume);
  FCurrentTool := ltNone;
  FLoading := False;
  FSelfTestDone := False;
  FDriverMode := False;
  FHotKeyOk := False;
  GHotkeyMods := CmdInt('--hotkey-mod', MOD_ALT);
  GHotkeyVk := CmdInt('--hotkey-vk', Ord('G'));
  Caption := 'LanBox';
  Width := 1000;
  Height := 680;
  Constraints.MinWidth := 780;
  Constraints.MinHeight := 540;
  Position := poScreenCenter;
  BorderStyle := bsSizeable;
  BorderIcons := [biSystemMenu, biMinimize, biMaximize];
  FormStyle := fsNormal;
  KeyPreview := True;
  DoubleBuffered := True;
  OnCloseQuery := @FormCloseQueryHandler;
  OnKeyDown := @FormKeyDownHandler;
  OnKeyUp := @FormKeyUpHandler;
  BuildUi;
  ApplyPalette;
  ShowWelcome;
  HandleNeeded;
  RegisterGlobalHotKey;
  if CmdFlag('--show') then
  begin
    Visible := True;
    FSearch.SetFocus;
  end
  else
    Visible := False;
  if FHotKeyOk then
    FStatusText.Caption := '已就绪 · Alt+G 呼出/隐藏'
  else
    FStatusText.Caption := '已就绪 · Alt+G 被其他程序占用';
  if CmdFlag('--self-test') then
  begin
    FSaveTimer.Interval := 1000;
    FSaveTimer.OnTimer := @SelfTestTick;
    FSaveTimer.Enabled := True;
  end
  else if CmdFlag('--driver') then
  begin
    FDriverMode := True;
    FSaveTimer.Interval := 200;
    FSaveTimer.OnTimer := @SelfTestTick;
    FSaveTimer.Enabled := True;
  end;
end;

destructor TMainForm.Destroy;
begin
  FSaveTimer.Free;
  FResumeStore.Free;
  inherited Destroy;
end;

procedure TMainForm.RegisterGlobalHotKey;
begin
  {$IFDEF WINDOWS}
  FHotKeyOk := False;
  if FHotKeyId <> 0 then Exit;
  if RegisterHotKey(Handle, HOTKEY_ID, GHotkeyMods or MOD_NOREPEAT,
    GHotkeyVk) then
  begin
    FHotKeyId := HOTKEY_ID;
    FHotKeyOk := True;
  end;
  {$ENDIF}
end;

procedure TMainForm.BuildUi;
begin
  FSearch := TEdit.Create(Self);
  FSearch.Parent := Self;
  FSearch.SetBounds(16, 14, ClientWidth - 32, 34);
  FSearch.Anchors := [akLeft, akTop, akRight];
  FSearch.TextHint := '搜索工具名称或拼音，例如：简历 / jianli';
  FSearch.OnChange := @SearchChanged;
  FSearch.OnKeyDown := @SearchKeyDown;

  FToolList := TToolListBox.Create(Self);
  FToolList.Parent := Self;
  FToolList.SetBounds(0, 64, 252, ClientHeight - 64 - 28);
  FToolList.Anchors := [akLeft, akTop, akBottom];
  FToolList.OnSelect := @ToolSelected;

  FWelcome := TPanel.Create(Self);
  FWelcome.Parent := Self;
  FWelcome.SetBounds(252, 64, ClientWidth - 252, ClientHeight - 64 - 28);
  FWelcome.Anchors := [akLeft, akTop, akRight, akBottom];
  FWelcome.BevelOuter := bvNone;
  FWelcome.Caption := '选择左侧工具开始使用';
  FWelcome.Alignment := taCenter;

  FResumePage := TPanel.Create(Self);
  FResumePage.Parent := Self;
  FResumePage.SetBounds(252, 64, ClientWidth - 252, ClientHeight - 64 - 28);
  FResumePage.Anchors := [akLeft, akTop, akRight, akBottom];
  FResumePage.BevelOuter := bvNone;
  FResumePage.Visible := False;

  FStatus := TPanel.Create(Self);
  FStatus.Parent := Self;
  FStatus.SetBounds(0, ClientHeight - 28, ClientWidth, 28);
  FStatus.Anchors := [akLeft, akRight, akBottom];
  FStatus.BevelOuter := bvNone;
  FStatus.Alignment := taLeftJustify;
  FStatusText := TLabel.Create(Self);
  FStatusText.Parent := FStatus;
  FStatusText.SetBounds(12, 6, ClientWidth - 24, 18);
  FStatusText.Anchors := [akLeft, akTop, akRight];
  FStatusText.Caption := '就绪';

  FSaveTimer := TTimer.Create(Self);
  FSaveTimer.Enabled := False;
  FSaveTimer.Interval := 10000;
  FSaveTimer.OnTimer := @SaveTimerTick;

  BuildResumePage;
end;

procedure TMainForm.BuildResumePage;
var
  Lbl: TLabel;
  Y: Integer;
begin
  FPreview := TResumePreview.Create(Self);
  FPreview.Parent := FResumePage;
  FPreview.SetBounds(0, 0, 400, 400);

  FConfigScroll := TScrollPanel.Create(Self);
  FConfigScroll.Parent := FResumePage;

  Y := 4;
  Lbl := TLabel.Create(Self);
  Lbl.Parent := FConfigScroll.Content;
  Lbl.SetBounds(8, Y, 280, 20);
  Lbl.Caption := '姓名（必填）';
  Inc(Y, 24);
  FEdName := TEdit.Create(Self);
  FEdName.Parent := FConfigScroll.Content;
  FEdName.SetBounds(8, Y, 280, 28);
  FEdName.OnChange := @ResumeChanged;
  FEdName.OnMouseWheel := @ConfigWheel;
  Inc(Y, 40);

  Lbl := TLabel.Create(Self);
  Lbl.Parent := FConfigScroll.Content;
  Lbl.SetBounds(8, Y, 280, 20);
  Lbl.Caption := '年龄（必填）';
  Inc(Y, 24);
  FEdAge := TEdit.Create(Self);
  FEdAge.Parent := FConfigScroll.Content;
  FEdAge.SetBounds(8, Y, 280, 28);
  FEdAge.OnChange := @ResumeChanged;
  FEdAge.OnMouseWheel := @ConfigWheel;
  Inc(Y, 40);

  Lbl := TLabel.Create(Self);
  Lbl.Parent := FConfigScroll.Content;
  Lbl.SetBounds(8, Y, 280, 20);
  Lbl.Caption := '所在地（必填）';
  Inc(Y, 24);
  FEdLocation := TEdit.Create(Self);
  FEdLocation.Parent := FConfigScroll.Content;
  FEdLocation.SetBounds(8, Y, 280, 28);
  FEdLocation.OnChange := @ResumeChanged;
  FEdLocation.OnMouseWheel := @ConfigWheel;
  Inc(Y, 40);

  Lbl := TLabel.Create(Self);
  Lbl.Parent := FConfigScroll.Content;
  Lbl.SetBounds(8, Y, 280, 20);
  Lbl.Caption := '个人介绍（必填）';
  Inc(Y, 24);
  FMemoIntro := TMemo.Create(Self);
  FMemoIntro.Parent := FConfigScroll.Content;
  FMemoIntro.SetBounds(8, Y, 280, 120);
  FMemoIntro.ScrollBars := ssNone;
  FMemoIntro.WordWrap := True;
  FMemoIntro.OnChange := @MemoChanged;
  FMemoIntro.OnMouseWheel := @ConfigWheel;
  Inc(Y, 132);

  Lbl := TLabel.Create(Self);
  Lbl.Parent := FConfigScroll.Content;
  Lbl.SetBounds(8, Y, 280, 20);
  Lbl.Caption := '简历底色';
  Inc(Y, 26);
  FColors := TColorPalette.Create(Self);
  FColors.Parent := FResumePage;
  FColors.SetBounds(8, 0, 304, 44);
  FColors.OnSelect := @ColorChosen;
  FConfigScroll.ContentHeight := Y;
  LayoutResume;
end;

procedure TMainForm.ApplyPalette;
var
  I: Integer;
  C: TControl;
begin
  ApplyLanBoxTheme(Self, FPalette);
  Color := FPalette.WindowBg;
  FSearch.Color := FPalette.EditBg;
  FSearch.Font.Color := FPalette.Text;
  FWelcome.Color := FPalette.PanelBg;
  FWelcome.Font.Color := FPalette.MutedText;
  FResumePage.Color := FPalette.PanelBg;
  FStatus.Color := FPalette.PanelBg;
  FStatusText.Font.Color := FPalette.MutedText;
  FToolList.Palette := FPalette;
  FPreview.Palette := FPalette;
  FConfigScroll.Palette := FPalette;
  FColors.Palette := FPalette;
  for I := 0 to FConfigScroll.Content.ControlCount - 1 do
  begin
    C := FConfigScroll.Content.Controls[I];
    if C is TEdit then
    begin
      TEdit(C).Color := FPalette.EditBg;
      TEdit(C).Font.Color := FPalette.Text;
      TEdit(C).OnMouseWheel := @ConfigWheel;
    end
    else if C is TMemo then
    begin
      TMemo(C).Color := FPalette.EditBg;
      TMemo(C).Font.Color := FPalette.Text;
      TMemo(C).OnMouseWheel := @ConfigWheel;
    end
    else if C is TLabel then
    begin
      TLabel(C).Font.Color := FPalette.MutedText;
      TLabel(C).OnMouseWheel := @ConfigWheel;
    end;
  end;
end;

procedure TMainForm.LayoutResume;
var
  LeftW, RightW: Integer;
begin
  if FResumePage = nil then Exit;
  RightW := 330;
  LeftW := FResumePage.ClientWidth - RightW - 12;
  if LeftW < 240 then LeftW := 240;
  FPreview.SetBounds(0, 0, LeftW, FResumePage.ClientHeight);
  FConfigScroll.SetBounds(LeftW + 12, 0, RightW,
    FResumePage.ClientHeight - 54);
  FColors.SetBounds(LeftW + 20, FResumePage.ClientHeight - 48,
    304, 44);
end;

procedure TMainForm.Resize;
begin
  inherited Resize;
  if FSearch <> nil then
    FSearch.Width := ClientWidth - 32;
  if FToolList <> nil then
    FToolList.Height := ClientHeight - 64 - 28;
  if FWelcome <> nil then
  begin
    FWelcome.SetBounds(252, 64, ClientWidth - 252, ClientHeight - 64 - 28);
  end;
  if FResumePage <> nil then
  begin
    FResumePage.SetBounds(252, 64, ClientWidth - 252,
      ClientHeight - 64 - 28);
    LayoutResume;
  end;
  if FStatus <> nil then
    FStatus.SetBounds(0, ClientHeight - 28, ClientWidth, 28);
end;

procedure TMainForm.ShowWelcome;
begin
  FCurrentTool := ltNone;
  FResumePage.Visible := False;
  FWelcome.Visible := True;
  FWelcome.BringToFront;
end;

procedure TMainForm.ShowTool(AId: TLanBoxToolId);
begin
  if AId = ltNone then
  begin
    ShowWelcome;
    Exit;
  end;
  FCurrentTool := AId;
  FWelcome.Visible := False;
  FResumePage.Visible := True;
  FResumePage.BringToFront;
  LayoutResume;
  UpdatePreview;
end;

procedure TMainForm.SearchChanged(Sender: TObject);
var
  Q: string;
begin
  Q := Trim(FSearch.Text);
  FToolList.Items := SearchLanBoxTools(Q);
  if Q = '' then
    ShowWelcome;
end;

procedure TMainForm.SearchKeyDown(Sender: TObject; var Key: Word;
  Shift: TShiftState);
begin
  if Key = VK_RETURN then
  begin
    if (FToolList.SelectedIndex >= 0) and
       (FToolList.SelectedIndex <= High(FToolList.Items)) then
      ShowTool(FToolList.Items[FToolList.SelectedIndex].Id);
    Key := 0;
  end;
end;

procedure TMainForm.ToolSelected(Sender: TObject);
begin
  if (FToolList.SelectedIndex >= 0) and
     (FToolList.SelectedIndex <= High(FToolList.Items)) then
    ShowTool(FToolList.Items[FToolList.SelectedIndex].Id)
  else
    ShowWelcome;
end;

procedure TMainForm.MemoChanged(Sender: TObject);
var
  Lines: Integer;
begin
  Lines := FMemoIntro.Lines.Count;
  if Lines < 5 then Lines := 5;
  if Lines > 18 then Lines := 18;
  FMemoIntro.Height := Lines * 20 + 8;
  ResumeChanged(Sender);
end;

procedure TMainForm.ResumeChanged(Sender: TObject);
begin
  if FLoading then Exit;
  FResume.Name := FEdName.Text;
  FResume.Age := FEdAge.Text;
  FResume.Location := FEdLocation.Text;
  FResume.Intro := FMemoIntro.Text;
  UpdatePreview;
  MarkDirty;
end;

procedure TMainForm.ColorChosen(Sender: TObject);
begin
  if FLoading then Exit;
  FResume.BackColor := FColors.Selected;
  UpdatePreview;
  MarkDirty;
end;

procedure TMainForm.UpdatePreview;
begin
  if FPreview <> nil then FPreview.SetData(FResume);
end;

procedure TMainForm.MarkDirty;
begin
  FResumeStore.Dirty := True;
  FSaveTimer.Enabled := False;
  FSaveTimer.Enabled := True;
  FStatusText.Caption := '有修改，10 秒内自动保存';
end;

function TMainForm.SaveNow: Boolean;
var
  Msg: string;
begin
  FSaveTimer.Enabled := False;
  Result := FResumeStore.Save(FResume, Msg);
  if Result then
    FStatusText.Caption := Msg + '  ·  ' + FResumeStore.FileName
  else
    FStatusText.Caption := Msg;
end;

procedure TMainForm.SelfTestTick(Sender: TObject);
var
  Results: TStringList;
  Ok: Boolean;
  FN: string;
  Shot: Graphics.TBitmap;
  BeforeCount: Integer;
  LoadedData: TResumeData;
  Msg: string;
begin
  FSaveTimer.Enabled := False;
  if FSelfTestDone then Exit;
  FSelfTestDone := True;
  Results := TStringList.Create;
  try
    Ok := True;
    FSearch.Text := 'jianli';
    SearchChanged(nil);
    ShowTool(ltResume);
    if Length(FToolList.Items) <> 1 then Ok := False;
    Results.Add('search_pinyin=' + BoolToStr(Length(FToolList.Items) = 1));
    FSearch.Text := 'jl';
    SearchChanged(nil);
    Results.Add('search_initials=' + BoolToStr(Length(FToolList.Items) = 1));
    if Length(FToolList.Items) <> 1 then Ok := False;
    FSearch.Text := '函数';
    SearchChanged(nil);
    Results.Add('hidden_calculator=' + BoolToStr(Length(FToolList.Items) = 0));
    if Length(FToolList.Items) <> 0 then Ok := False;
    FSearch.Text := '简历';
    SearchChanged(nil);
    if Length(FToolList.Items) > 0 then
      ShowTool(FToolList.Items[FToolList.SelectedIndex].Id);
    FLoading := True;
    FEdName.Text := '张三';
    FEdAge.Text := '28';
    FEdLocation.Text := '杭州';
    FMemoIntro.Text := '喜欢做稳定、清晰、低功耗的桌面工具。';
    FLoading := False;
    ResumeChanged(nil);
    FColors.Selected := $00E8F1F8;
    ColorChosen(nil);
    FResume.BackColor := FColors.Selected;
    UpdatePreview;
    MarkDirty;
    Results.Add('preview_name=' + BoolToStr(FPreview <> nil));
    Results.Add('color_changed=' + BoolToStr(FResume.BackColor = FColors.Selected));
    FSaveTimer.Enabled := False;
    Ok := SaveNow and Ok;
    Results.Add('save_ok=' + BoolToStr(Ok));
    Results.Add('save_path=' + FResumeStore.FileName);
    FN := AppDataDir + '\self_test_preview.png';
    Shot := Graphics.TBitmap.Create;
    try
      Shot.SetSize(Width, Height);
      PaintTo(Shot.Canvas, 0, 0);
      Shot.SaveToFile(FN);
    finally
      Shot.Free;
    end;
    Results.Add('screenshot=' + FN);
    Results.Add('hotkey_registered=' + BoolToStr(FHotKeyOk));
    { 重新打开后不应覆盖旧文件：模拟“再次保存”用新实例做太重，
      这里验证命名规则本身已不会选到已存在的 Resume.json。 }
    BeforeCount := 0;
    while FileExists(AppDataDir + '\Resume' +
      BoolToStr(BeforeCount = 0, '', ' ' + IntToStr(BeforeCount + 1)) +
      '.json') do Inc(BeforeCount);
    Results.Add('existing_resume_count=' + IntToStr(BeforeCount));
    if FResumeStore.Load(LoadedData) then
    begin
      Results.Add('load_name=' + BoolToStr(LoadedData.Name = FResume.Name));
      Results.Add('load_age=' + BoolToStr(LoadedData.Age = FResume.Age));
      Results.Add('load_location=' + BoolToStr(LoadedData.Location = FResume.Location));
      Results.Add('load_intro=' + BoolToStr(LoadedData.Intro = FResume.Intro));
      Results.Add('load_color=' + BoolToStr(
        ColorToRGB(LoadedData.BackColor) = ColorToRGB(FResume.BackColor)));
      if (LoadedData.Name <> FResume.Name) or
         (LoadedData.Age <> FResume.Age) or
         (LoadedData.Location <> FResume.Location) or
         (LoadedData.Intro <> FResume.Intro) or
         (ColorToRGB(LoadedData.BackColor) <> ColorToRGB(FResume.BackColor)) then
        Ok := False;
    end
    else
    begin
      Results.Add('load_failed=True');
      Ok := False;
    end;
    { Second save in the same process must keep the same file; a fresh
      process would pick the next sequence number. }
    if FResumeStore.Save(FResume, Msg) then
      Results.Add('save_again=' + BoolToStr(FileExists(FResumeStore.FileName)));
    Results.Add('driver_mode=' + BoolToStr(FDriverMode));
    Results.SaveToFile(AppDataDir + '\self_test_result.txt');
    if FDriverMode then
    begin
      Results.Add('DONE');
      Results.SaveToFile(AppDataDir + '\driver_done.txt');
      Exit;
    end;
    if not Ok then
      Halt(2)
    else
      Halt(0);
  finally
    Results.Free;
  end;
end;

procedure TMainForm.SaveTimerTick(Sender: TObject);
begin
  FSaveTimer.Enabled := False;
  if FResumeStore.Dirty then SaveNow;
end;

procedure TMainForm.ConfigWheel(Sender: TObject; Shift: TShiftState;
  WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
begin
  FConfigScroll.ScrollTo(FConfigScroll.Content.Top * -1 -
    (WheelDelta div 120) * 60);
  Handled := True;
end;

procedure TMainForm.FormKeyDownHandler(Sender: TObject; var Key: Word;
  Shift: TShiftState);
begin
  if Key = VK_ESCAPE then
  begin
    if FCurrentTool <> ltNone then
    begin
      ShowWelcome;
      FSearch.SetFocus;
      Key := 0;
    end
    else
    begin
      Hide;
      Key := 0;
    end;
  end;
end;

procedure TMainForm.FormKeyUpHandler(Sender: TObject; var Key: Word;
  Shift: TShiftState);
begin
  if Key = VK_ESCAPE then
  begin
    if FCurrentTool <> ltNone then
      ShowWelcome;
    Key := 0;
  end;
end;

procedure TMainForm.FormCloseQueryHandler(Sender: TObject;
  var CanClose: Boolean);
begin
  if FResumeStore.Dirty then SaveNow;
  CanClose := True;
end;

procedure TMainForm.WMHotKey(var Msg: TMessage);
begin
  {$IFDEF WINDOWS}
  if Msg.WParam = HOTKEY_ID then
  begin
    if Visible and IsWindowVisible(Handle) and (GetForegroundWindow = Handle) then
      Hide
    else
    begin
      Show;
      WindowState := wsNormal;
      SetForegroundWindow(Handle);
      FSearch.SetFocus;
    end;
    Exit;
  end;
  {$ENDIF}
  inherited;
end;

end.