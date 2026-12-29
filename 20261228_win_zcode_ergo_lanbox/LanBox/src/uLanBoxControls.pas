unit uLanBoxControls;

{$mode objfpc}{$H+}{$codepage utf8}

interface

uses
  Classes, SysUtils, Types, Controls, Forms, Graphics, LCLType, LCLIntf, StdCtrls, ExtCtrls,
  uLanBoxTheme, uLanBoxTools, uLanBoxData;

type
  TThinScrollBar = class(TCustomControl)
  private
    FPalette: TLanBoxPalette;
    FTotal, FPage, FPosition: Integer;
    FDragging: Boolean;
    FDragOffset: Integer;
    FOnChange: TNotifyEvent;
    FHot: Boolean;
    function ThumbRect: TRect;
    procedure SetPalette(const AValue: TLanBoxPalette);
    procedure SetParams(ATotal, APage, APosition: Integer);
    procedure SetPosition(AValue: Integer);
  protected
    procedure Paint; override;
    procedure MouseDown(Button: TMouseButton; Shift: TShiftState;
      X, Y: Integer); override;
    procedure MouseMove(Shift: TShiftState; X, Y: Integer); override;
    procedure MouseUp(Button: TMouseButton; Shift: TShiftState;
      X, Y: Integer); override;
    procedure MouseEnter; override;
    procedure MouseLeave; override;
  public
    constructor Create(AOwner: TComponent); override;
    property Palette: TLanBoxPalette read FPalette write SetPalette;
    property Total: Integer read FTotal;
    property PageSize: Integer read FPage;
    property Position: Integer read FPosition write SetPosition;
    property OnChange: TNotifyEvent read FOnChange write FOnChange;
  end;

  TToolListBox = class(TCustomControl)
  private
    FPalette: TLanBoxPalette;
    FItems: TLanBoxToolArray;
    FSelected: Integer;
    FScroll: Integer;
    FRowHeight: Integer;
    FBar: TThinScrollBar;
    FOnSelect: TNotifyEvent;
    procedure SetPalette(const AValue: TLanBoxPalette);
    procedure SetItems(const AItems: TLanBoxToolArray);
    procedure SetSelected(AValue: Integer);
    procedure UpdateBar;
    procedure BarChanged(Sender: TObject);
    function ItemAt(Y: Integer): Integer;
  protected
    procedure Paint; override;
    procedure Resize; override;
    procedure MouseDown(Button: TMouseButton; Shift: TShiftState;
      X, Y: Integer); override;
    procedure DoMouseWheel(Sender: TObject; Shift: TShiftState;
      WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
  public
    constructor Create(AOwner: TComponent); override;
    procedure MakeSelectionVisible;
    property Palette: TLanBoxPalette read FPalette write SetPalette;
    property Items: TLanBoxToolArray read FItems write SetItems;
    property SelectedIndex: Integer read FSelected write SetSelected;
    property OnSelect: TNotifyEvent read FOnSelect write FOnSelect;
  end;

  TScrollPanel = class(TCustomControl)
  private
    FPalette: TLanBoxPalette;
    FContent: TPanel;
    FBar: TThinScrollBar;
    FScroll: Integer;
    FContentHeight: Integer;
    procedure SetPalette(const AValue: TLanBoxPalette);
    procedure SetContentHeight(AValue: Integer);
    procedure UpdateBar;
    procedure BarChanged(Sender: TObject);
  protected
    procedure Paint; override;
    procedure Resize; override;
    procedure DoMouseWheel(Sender: TObject; Shift: TShiftState;
      WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
  public
    constructor Create(AOwner: TComponent); override;
    property Palette: TLanBoxPalette read FPalette write SetPalette;
    property Content: TPanel read FContent;
    property ContentHeight: Integer read FContentHeight write SetContentHeight;
    procedure ScrollTo(Y: Integer);
  end;

  TResumePreview = class(TCustomControl)
  private
    FPalette: TLanBoxPalette;
    FData: TResumeData;
    FScroll: Integer;
    FBar: TThinScrollBar;
    procedure SetPalette(const AValue: TLanBoxPalette);
    procedure UpdateMetrics;
    procedure BarChanged(Sender: TObject);
  protected
    procedure Paint; override;
    procedure Resize; override;
    procedure DoMouseWheel(Sender: TObject; Shift: TShiftState;
      WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
  public
    constructor Create(AOwner: TComponent); override;
    procedure SetData(const AData: TResumeData);
    property Palette: TLanBoxPalette read FPalette write SetPalette;
  end;

  TColorPalette = class(TCustomControl)
  private
    FPalette: TLanBoxPalette;
    FColors: array of TColor;
    FSelected: TColor;
    FOnSelect: TNotifyEvent;
    procedure SetPalette(const AValue: TLanBoxPalette);
    procedure SetSelected(AValue: TColor);
  protected
    procedure Paint; override;
    procedure MouseDown(Button: TMouseButton; Shift: TShiftState;
      X, Y: Integer); override;
  public
    constructor Create(AOwner: TComponent); override;
    property Palette: TLanBoxPalette read FPalette write SetPalette;
    property Selected: TColor read FSelected write SetSelected;
    property OnSelect: TNotifyEvent read FOnSelect write FOnSelect;
  end;

implementation

constructor TThinScrollBar.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  ControlStyle := ControlStyle + [csOpaque];
  Width := 7;
  FPage := 1;
  FTotal := 1;
  FPosition := 0;
end;

function TThinScrollBar.ThumbRect: TRect;
var
  Track, Len, Pos, Range: Integer;
begin
  Track := ClientHeight;
  Range := FTotal - FPage;
  if (Range <= 0) or (FTotal <= 0) then
  begin
    Len := Track;
    Pos := 0;
  end
  else
  begin
    Len := Round(Track * FPage / FTotal);
    if Len < 24 then Len := 24;
    if Len > Track then Len := Track;
    Pos := Round((Track - Len) * FPosition / Range);
  end;
  Result := Rect(1, Pos, ClientWidth - 1, Pos + Len);
end;

procedure TThinScrollBar.Paint;
var
  R: TRect;
begin
  Canvas.Brush.Color := FPalette.ScrollTrack;
  Canvas.FillRect(ClientRect);
  R := ThumbRect;
  if FHot or FDragging then
    Canvas.Brush.Color := FPalette.ScrollThumbHot
  else
    Canvas.Brush.Color := FPalette.ScrollThumb;
  Canvas.FillRect(R);
end;

procedure TThinScrollBar.SetPalette(const AValue: TLanBoxPalette);
begin
  FPalette := AValue;
  Invalidate;
end;

procedure TThinScrollBar.SetParams(ATotal, APage, APosition: Integer);
begin
  FTotal := ATotal;
  FPage := APage;
  if FPage < 1 then FPage := 1;
  FPosition := APosition;
  if FPosition < 0 then FPosition := 0;
  if FPosition > FTotal - FPage then FPosition := FTotal - FPage;
  if FPosition < 0 then FPosition := 0;
  Visible := FTotal > FPage;
  Invalidate;
end;

procedure TThinScrollBar.SetPosition(AValue: Integer);
begin
  if AValue < 0 then AValue := 0;
  if AValue > FTotal - FPage then AValue := FTotal - FPage;
  if AValue < 0 then AValue := 0;
  if FPosition = AValue then Exit;
  FPosition := AValue;
  Invalidate;
  if Assigned(FOnChange) then FOnChange(Self);
end;

procedure TThinScrollBar.MouseDown(Button: TMouseButton; Shift: TShiftState;
  X, Y: Integer);
var
  R: TRect;
begin
  inherited MouseDown(Button, Shift, X, Y);
  if Button <> mbLeft then Exit;
  R := ThumbRect;
  if PtInRect(R, Point(X, Y)) then
  begin
    FDragging := True;
    FDragOffset := Y - R.Top;
    MouseCapture := True;
  end
  else
  begin
    if Y < R.Top then SetPosition(FPosition - FPage)
    else SetPosition(FPosition + FPage);
  end;
end;

procedure TThinScrollBar.MouseMove(Shift: TShiftState; X, Y: Integer);
var
  R: TRect;
  Range, NewPos: Integer;
begin
  inherited MouseMove(Shift, X, Y);
  if not FDragging then Exit;
  R := ThumbRect;
  Range := FTotal - FPage;
  if (Range <= 0) or (ClientHeight - (R.Bottom - R.Top) <= 0) then Exit;
  NewPos := Round(Range * (Y - FDragOffset) /
    (ClientHeight - (R.Bottom - R.Top)));
  SetPosition(NewPos);
end;

procedure TThinScrollBar.MouseUp(Button: TMouseButton; Shift: TShiftState;
  X, Y: Integer);
begin
  inherited MouseUp(Button, Shift, X, Y);
  if Button = mbLeft then
  begin
    FDragging := False;
    MouseCapture := False;
    Invalidate;
  end;
end;

procedure TThinScrollBar.MouseEnter;
begin
  inherited MouseEnter;
  FHot := True;
  Invalidate;
end;

procedure TThinScrollBar.MouseLeave;
begin
  inherited MouseLeave;
  FHot := False;
  Invalidate;
end;

{ TToolListBox }

constructor TToolListBox.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  ControlStyle := ControlStyle + [csOpaque];
  DoubleBuffered := True;
  FRowHeight := 64;
  FSelected := -1;
  FBar := TThinScrollBar.Create(Self);
  FBar.Parent := Self;
  FBar.OnChange := @BarChanged;
  OnMouseWheel := @DoMouseWheel;
end;

procedure TToolListBox.SetPalette(const AValue: TLanBoxPalette);
begin
  FPalette := AValue;
  FBar.Palette := AValue;
  Invalidate;
end;

procedure TToolListBox.SetItems(const AItems: TLanBoxToolArray);
var
  OldId: TLanBoxToolId;
  I: Integer;
begin
  OldId := ltNone;
  if (FSelected >= 0) and (FSelected <= High(FItems)) then
    OldId := FItems[FSelected].Id;
  FItems := AItems;
  FSelected := -1;
  for I := 0 to High(FItems) do
    if FItems[I].Id = OldId then
    begin
      FSelected := I;
      Break;
    end;
  if FSelected < 0 then
    if Length(FItems) > 0 then FSelected := 0;
  if FScroll > Length(FItems) * FRowHeight - ClientHeight then
    FScroll := Length(FItems) * FRowHeight - ClientHeight;
  if FScroll < 0 then FScroll := 0;
  UpdateBar;
  Invalidate;
end;

procedure TToolListBox.SetSelected(AValue: Integer);
begin
  if AValue < -1 then AValue := -1;
  if AValue >= Length(FItems) then AValue := Length(FItems) - 1;
  if FSelected = AValue then Exit;
  FSelected := AValue;
  MakeSelectionVisible;
  Invalidate;
  if Assigned(FOnSelect) then FOnSelect(Self);
end;

procedure TToolListBox.MakeSelectionVisible;
var
  TopY, Bottom: Integer;
begin
  if (FSelected < 0) or (FSelected > High(FItems)) then Exit;
  TopY := FSelected * FRowHeight;
  Bottom := TopY + FRowHeight;
  if TopY < FScroll then FScroll := TopY
  else if Bottom > FScroll + ClientHeight then
    FScroll := Bottom - ClientHeight;
  UpdateBar;
  Invalidate;
end;

procedure TToolListBox.UpdateBar;
begin
  FBar.SetBounds(ClientWidth - 8, 0, 8, ClientHeight);
  FBar.SetParams(Length(FItems) * FRowHeight, ClientHeight, FScroll);
  FScroll := FBar.Position;
end;

procedure TToolListBox.BarChanged(Sender: TObject);
begin
  FScroll := FBar.Position;
  Invalidate;
end;

function TToolListBox.ItemAt(Y: Integer): Integer;
begin
  Result := (Y + FScroll) div FRowHeight;
  if (Result < 0) or (Result > High(FItems)) then Result := -1;
end;

procedure TToolListBox.Paint;
var
  I, Y, TextRight: Integer;
  R: TRect;
  TitleStyle, SubStyle: TTextStyle;
begin
  Canvas.Brush.Color := FPalette.PanelBg;
  Canvas.FillRect(ClientRect);
  if Length(FItems) = 0 then
  begin
    Canvas.Font.Color := FPalette.MutedText;
    Canvas.Font.Size := 10;
    R := Rect(16, 16, ClientWidth - 16, 48);
    FillChar(TitleStyle, SizeOf(TitleStyle), 0);
    TitleStyle.WordBreak := True;
    Canvas.TextRect(R, R.Left, R.Top, '没有匹配的工具', TitleStyle);
    Exit;
  end;
  TextRight := ClientWidth - 18;
  for I := 0 to High(FItems) do
  begin
    Y := I * FRowHeight - FScroll;
    if Y + FRowHeight < 0 then Continue;
    if Y > ClientHeight then Break;
    R := Rect(8, Y + 4, TextRight, Y + FRowHeight - 4);
    if I = FSelected then
    begin
      Canvas.Brush.Color := FPalette.SelectionBg;
      Canvas.FillRect(R);
      Canvas.Brush.Color := FPalette.Accent;
      Canvas.FillRect(Rect(R.Left, R.Top, R.Left + 3, R.Bottom));
    end;
    Canvas.Font.Color := FPalette.Text;
    Canvas.Font.Size := 11;
    Canvas.Font.Style := [fsBold];
    R := Rect(18, Y + 10, TextRight - 8, Y + 32);
    FillChar(TitleStyle, SizeOf(TitleStyle), 0);
    TitleStyle.SingleLine := True;
    TitleStyle.EndEllipsis := True;
    Canvas.TextRect(R, R.Left, R.Top, FItems[I].Title, TitleStyle);
    Canvas.Font.Style := [];
    Canvas.Font.Size := 9;
    Canvas.Font.Color := FPalette.MutedText;
    R := Rect(18, Y + 36, TextRight - 8, Y + 54);
    FillChar(SubStyle, SizeOf(SubStyle), 0);
    SubStyle.SingleLine := True;
    SubStyle.EndEllipsis := True;
    Canvas.TextRect(R, R.Left, R.Top, FItems[I].Subtitle, SubStyle);
  end;
end;

procedure TToolListBox.Resize;
begin
  inherited Resize;
  UpdateBar;
end;

procedure TToolListBox.MouseDown(Button: TMouseButton; Shift: TShiftState;
  X, Y: Integer);
var
  Idx: Integer;
begin
  inherited MouseDown(Button, Shift, X, Y);
  if Button <> mbLeft then Exit;
  Idx := ItemAt(Y);
  if Idx >= 0 then SetSelected(Idx);
end;

procedure TToolListBox.DoMouseWheel(Sender: TObject; Shift: TShiftState;
  WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
begin
  FBar.Position := FScroll - (WheelDelta div 120) * FRowHeight * 2;
  Handled := True;
end;

{ TScrollPanel }

constructor TScrollPanel.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  ControlStyle := ControlStyle + [csOpaque];
  DoubleBuffered := True;
  FContent := TPanel.Create(Self);
  FContent.Parent := Self;
  FContent.BevelOuter := bvNone;
  FContent.Left := 0;
  FContent.Top := 0;
  FBar := TThinScrollBar.Create(Self);
  FBar.Parent := Self;
  FBar.OnChange := @BarChanged;
  FContentHeight := 400;
  OnMouseWheel := @DoMouseWheel;
end;

procedure TScrollPanel.SetPalette(const AValue: TLanBoxPalette);
begin
  FPalette := AValue;
  FContent.Color := AValue.PanelBg;
  FContent.Font.Color := AValue.Text;
  FBar.Palette := AValue;
  Invalidate;
end;

procedure TScrollPanel.SetContentHeight(AValue: Integer);
begin
  FContentHeight := AValue;
  UpdateBar;
end;

procedure TScrollPanel.UpdateBar;
begin
  FContent.SetBounds(0, -FScroll, ClientWidth - 10, FContentHeight);
  FBar.SetBounds(ClientWidth - 8, 0, 8, ClientHeight);
  FBar.SetParams(FContentHeight, ClientHeight, FScroll);
  FScroll := FBar.Position;
  FContent.Top := -FScroll;
end;

procedure TScrollPanel.BarChanged(Sender: TObject);
begin
  FScroll := FBar.Position;
  FContent.Top := -FScroll;
end;

procedure TScrollPanel.ScrollTo(Y: Integer);
begin
  FBar.Position := Y;
end;

procedure TScrollPanel.Paint;
begin
  Canvas.Brush.Color := FPalette.PanelBg;
  Canvas.FillRect(ClientRect);
end;

procedure TScrollPanel.Resize;
begin
  inherited Resize;
  UpdateBar;
end;

procedure TScrollPanel.DoMouseWheel(Sender: TObject; Shift: TShiftState;
  WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
begin
  FBar.Position := FScroll - (WheelDelta div 120) * 60;
  Handled := True;
end;

{ TResumePreview }

constructor TResumePreview.Create(AOwner: TComponent);
begin
  inherited Create(AOwner);
  ControlStyle := ControlStyle + [csOpaque];
  DoubleBuffered := True;
  FBar := TThinScrollBar.Create(Self);
  FBar.Parent := Self;
  FBar.OnChange := @BarChanged;
  FData.BackColor := clWhite;
  OnMouseWheel := @DoMouseWheel;
end;

procedure TResumePreview.SetPalette(const AValue: TLanBoxPalette);
begin
  FPalette := AValue;
  FBar.Palette := AValue;
  Invalidate;
end;

procedure TResumePreview.SetData(const AData: TResumeData);
begin
  FData := AData;
  UpdateMetrics;
  Invalidate;
end;

procedure TResumePreview.UpdateMetrics;
var
  R: TRect;
  H: Integer;
begin
  if Canvas.HandleAllocated then
  begin
    Canvas.Font.Size := 11;
    R := Rect(0, 0, ClientWidth - 70, 1000);
    H := DrawText(Canvas.Handle, PChar(FData.Intro), -1, R,
      DT_WORDBREAK or DT_CALCRECT);
    H := 30 + 42 + 24 + H + 40;
  end
  else
    H := 400;
  FBar.SetBounds(ClientWidth - 8, 0, 8, ClientHeight);
  FBar.SetParams(H, ClientHeight, FScroll);
  FScroll := FBar.Position;
end;

procedure TResumePreview.BarChanged(Sender: TObject);
begin
  FScroll := FBar.Position;
  Invalidate;
end;

procedure TResumePreview.Paint;
var
  R: TRect;
  Y: Integer;
  Ts: TTextStyle;
  Line: string;
begin
  Canvas.Brush.Color := FData.BackColor;
  Canvas.FillRect(ClientRect);
  Canvas.Font.Color := $00282828;
  Y := 26 - FScroll;
  if Trim(FData.Name) = '' then Line := '姓名预览' else Line := FData.Name;
  Canvas.Font.Name := 'Microsoft YaHei UI';
  Canvas.Font.Size := 22;
  Canvas.Font.Style := [fsBold];
  R := Rect(26, Y, ClientWidth - 46, Y + 40);
  FillChar(Ts, SizeOf(Ts), 0);
  Ts.SingleLine := True;
  Ts.EndEllipsis := True;
  Canvas.TextRect(R, R.Left, R.Top, Line, Ts);
  Y := Y + 48;
  Canvas.Font.Size := 11;
  Canvas.Font.Style := [];
  Line := '';
  if FData.Age <> '' then Line := FData.Age + ' 岁';
  if FData.Location <> '' then
  begin
    if Line <> '' then Line := Line + '   ·   ';
    Line := Line + FData.Location;
  end;
  if Line = '' then Line := '年龄 · 所在地';
  R := Rect(26, Y, ClientWidth - 46, Y + 26);
  Canvas.TextRect(R, R.Left, R.Top, Line, Ts);
  Y := Y + 38;
  Canvas.Brush.Color := $00D0D0D0;
  Canvas.FillRect(Rect(26, Y, ClientWidth - 46, Y + 1));
  Y := Y + 16;
  if Trim(FData.Intro) = '' then Line := '这里会实时显示个人介绍。' else
    Line := FData.Intro;
  Canvas.Font.Size := 11;
  R := Rect(26, Y, ClientWidth - 56, ClientHeight);
  FillChar(Ts, SizeOf(Ts), 0);
  Ts.WordBreak := True;
  Canvas.TextRect(R, R.Left, R.Top, Line, Ts);
end;

procedure TResumePreview.Resize;
begin
  inherited Resize;
  UpdateMetrics;
end;

procedure TResumePreview.DoMouseWheel(Sender: TObject; Shift: TShiftState;
  WheelDelta: Integer; MousePos: TPoint; var Handled: Boolean);
begin
  FBar.Position := FScroll - (WheelDelta div 120) * 80;
  Handled := True;
end;

{ TColorPalette }

constructor TColorPalette.Create(AOwner: TComponent);
const
  Defaults: array[0..7] of TColor =
    ($00FFFFFF, $00F5F0E8, $00E8F1F8, $00EAF4EA, $00F8EAEA,
     $00F0EAF8, $00E8E8E8, $00282828);
var
  I: Integer;
begin
  inherited Create(AOwner);
  ControlStyle := ControlStyle + [csOpaque];
  SetLength(FColors, Length(Defaults));
  for I := 0 to High(Defaults) do FColors[I] := Defaults[I];
  FSelected := FColors[0];
end;

procedure TColorPalette.SetPalette(const AValue: TLanBoxPalette);
begin
  FPalette := AValue;
  Invalidate;
end;

procedure TColorPalette.SetSelected(AValue: TColor);
begin
  if FSelected = AValue then Exit;
  FSelected := AValue;
  Invalidate;
end;

procedure TColorPalette.Paint;
var
  I, X: Integer;
  R: TRect;
begin
  Canvas.Brush.Color := FPalette.PanelBg;
  Canvas.FillRect(ClientRect);
  X := 0;
  for I := 0 to High(FColors) do
  begin
    R := Rect(X, 4, X + 30, 34);
    Canvas.Brush.Color := FColors[I];
    Canvas.FillRect(R);
    if FColors[I] = FSelected then
    begin
      Canvas.Pen.Color := FPalette.Accent;
      Canvas.Pen.Width := 2;
    end
    else
    begin
      Canvas.Pen.Color := FPalette.Border;
      Canvas.Pen.Width := 1;
    end;
    Canvas.Frame(R);
    Inc(X, 38);
  end;
end;

procedure TColorPalette.MouseDown(Button: TMouseButton; Shift: TShiftState;
  X, Y: Integer);
var
  I: Integer;
begin
  inherited MouseDown(Button, Shift, X, Y);
  if Button <> mbLeft then Exit;
  I := X div 38;
  if (I >= 0) and (I <= High(FColors)) and (Y >= 0) and (Y <= 40) then
  begin
    FSelected := FColors[I];
    Invalidate;
    if Assigned(FOnSelect) then FOnSelect(Self);
  end;
end;

end.