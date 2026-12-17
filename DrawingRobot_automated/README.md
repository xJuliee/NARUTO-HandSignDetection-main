# Hand Gesture Drawing Robot

[English](#english) · [日本語](#japanese)

## English

The controller receives a hand sign label over TCP, selects the matching G-code file, and saves it as `selected.gcode`. It can also send the commands to an Arduino running GRBL to draw the outline on an XY stage.

### Quick start without hardware

Use Python 3.10 or later. Run the commands from `DrawingRobot_automated`. Keep the two trajectory folders next to `main.py`.

| Folder | Purpose |
| --- | --- |
| `dry_run_outline/` | Default trajectories for checking motion with the pen removed |
| `gcodes_outline/` | Drawing trajectories with pen commands |

Start the receiver in PowerShell.

```powershell
python main.py
```

Open a second terminal in the same folder and send a test label.

```powershell
python send_shape.py Ox
```

The sender should print `OK ox`. Check that `selected.gcode` matches `dry_run_outline/ox.gcode`. The default mode only saves the file. Press Ctrl+C in the first terminal to stop the receiver.

Run `python -m unittest -v` to test the receiver with temporary files. These tests require neither the trajectory folders nor an Arduino.

### Connect the recognition program

Run one TCP server on the robot control PC. The recognition program acts as the client. On a single PC, use `127.0.0.1`. For two PCs on a trusted LAN, replace the example addresses below with the actual IPv4 addresses.

| PC | Example address |
| --- | --- |
| Robot controller (receiver) | `192.168.1.10` |
| Image recognition (sender) | `192.168.1.20` |

On the controller, start the receiver in save-only mode.

```powershell
python main.py --host 192.168.1.10 --sender-ip 192.168.1.20
```

On the recognition PC, make `send_shape.py` available to Python. Call this function once per confirmed gesture.

```python
from send_shape import send_shape

send_shape("Ox", "192.168.1.10")
```

**Accepted labels** (case-insensitive)

```text
ox bear ram horse monkey rat dragon serpent bird hare tiger dog
```

Use `bear` and `serpent` exactly as listed. The receiver does not accept `boar` or `snake` as aliases.

**TCP protocol**

- Use port `8765`. Send one ASCII label per line, ending with LF. Each message may contain up to 64 bytes including LF.
- Open a connection for each label or reuse one connection. Read one reply per line. The receiver closes idle connections after 300 seconds.
- `OK ox` confirms that the file was saved and, if drawing is enabled, the job was accepted. Wait for `Completed ox` on the controller to confirm completion.
- `ERROR busy` means the current job is still running. The receiver discards the new request.
- Send each confirmed gesture only once. Repeating a label after completion starts another job. Avoid automatic retries after a disconnect because the first request may already have been accepted.

### Run the XY stage

**With a serial port enabled, even the default dry-run trajectories move the stage.** Remove the pen for the first test. Check that the stage has 40 mm of clearance in both +X and +Y from the drawing origin. Verify that this covers the selected trajectory. Close UGS and any other program using the serial port.

Install pySerial, position the stage at the drawing origin, and replace `COM3` with your port.

```powershell
python -m pip install -r requirements.txt
python main.py --serial-port COM3 --origin-here
```

The controller sets the current position to work coordinates X=0, Y=0. An accepted label now triggers motion. For LAN operation, also supply `--host` and `--sender-ip` as above. To draw with the pen, first verify that `M5` and `M3 S50` operate the pen correctly, then add `--directory gcodes_outline`.

The supplied trajectories are expected to return to the work origin. The controller checks GRBL's idle state and origin before and after each job. On a motion error, it requests a feed hold and ends the drawing session.

### Select or draw a shape without TCP

Export a file without connecting to the Arduino.

```powershell
python drawing_automation.py Ox --output selected.gcode
```

You can also select a trajectory directly in Python.

```python
from drawing_automation import export_gcode

export_gcode("Ox", "selected.gcode")
```

To run a single trajectory on the stage after the checks above, use the standalone controller.

```powershell
python drawing_automation.py bear --port COM3 --origin-here
```

Omit the label to read one label per line from standard input. In this mode, consecutive identical labels trigger one drawing. Send a blank line to allow the same label again. TCP handles each message separately.

### Optional switch-based homing

Use `--home-origin` only after testing GRBL's `$H` independently in UGS, verifying both switches and confirming the machine coordinates of a safe drawing origin. Raise the pen first. For CoreXY, check that the firmware's `config.h` assigns X and Y to separate homing cycles. The standalone `home_x.py` checks the X axis only and does not establish a two-axis origin.

Replace the placeholders with verified machine coordinates in millimeters.

```text
python drawing_automation.py bear --port COM3 --home-origin X_MM Y_MM
```

The controller runs `$H`, moves to the specified machine position using `G53`, then sends `G92 X0 Y0`. GRBL must report `MPos`. Check `$10` if it is missing on GRBL 0.9i. GRBL tracks commanded steps. Detecting missed steps or manual displacement requires rehoming or position feedback.

---

<a id="japanese"></a>

## 日本語

### 画像認識ラベルからG-codeを選ぶ

### TCP受信を起動する

Python 3.10以上を推奨。PowerShellでこのフォルダに移動し、次のコマンドを実行します。

```powershell
python main.py
```

同じPCの別のターミナルで同じフォルダに移動します。

```powershell
python send_shape.py Ox
```

初期設定は保存のみです。OK ox が返り、selected.gcode が ox.gcode と同じ内容になれば成功です。
受信終了は Ctrl+C。
python -m unittest -v で仮データによるテストができます。

#### 画像認識担当者向け

TCPサーバーは制御側で1つだけ起動します。画像認識側はクライアントとして接続します。
別PCの場合、信頼できるLANで受信側を次のように起動します。IPは例です。実際の両PCのIPv4に置き換えてください。

```powershell
python main.py --host 192.168.1.10 --sender-ip 192.168.1.20
```

送信側の例（send_shape.py をインポートできる場所に置く）。

```python
from send_shape import send_shape
send_shape("Ox", "192.168.1.10")
```

- TCP 8765。ASCIIで1行1件、末尾に改行 LF、改行込み64バイト以内。大文字小文字は区別しません。
- 1件ごとの再接続と持続接続に対応。受信待ち300秒で切断します。各行に対する応答を1行ずつ読み取ってください。
- OK は保存または描画受付を意味します。描画完了は受信側の Completed 表示で確認します。
- 描画中は ERROR busy を返し、予約しません。通信切断時の自動再送は二重描画につながるため避けてください。
- TCPでは同じラベルも別イベントとして処理します。認識側で確定時に1回だけ送信してください。
- 対応ラベルは ox bear ram horse monkey rat dragon serpent bird hare tiger dog です。
  snake と serpent、boar と bear は別の文字列です。送信側の実際のラベルと図形の対応を確認してください。

#### 実機を使う場合

python -m pip install -r requirements.txt でpySerialを導入します。
下記の原点と可動範囲の注意を先に確認してください。dry_run_outline でも軸は動きます。
原点設定済みの現在位置を使う例は次の通りです。

```powershell
python main.py --serial-port COM3 --origin-here
```

このモードでは受信すると実機が動きます。LAN利用時は --host と --sender-ip も指定します。
home_x.py は独立したX軸確認用です。起動時には自動実行しません。
X軸のみの原点復帰でXY両軸の機械座標を確定することはできません。

### 軌道データ
既存の dry_run_outline/ と gcodes_outline/ をこのフォルダに置きます。初期設定は
`dry_run_outline` です。ペンを外して軌道を確認できます。
`--directory gcodes_outline` で描画用のファイルを選びます。
描画用の `M5` と `M3 S50` は、実機の昇降と一致することを確認してから使います。

### PCでファイルを出力

ターミナルで `python drawing_automation.py Ox --output selected.gcode` を実行します。
Arduinoの接続は不要です。認識側Pythonから呼ぶ場合は次のとおりです。

```python
from drawing_automation import export_gcode

# result は画像認識から取得した文字列
export_gcode(result, "selected.gcode")
```


### 描画する場合

初回はペンを外し、描画原点から機体の +X と +Y にそれぞれ40 mmの余裕があることを
確認します。UGSなどCOMポートを使用しているソフトを閉じます。
pySerialをインストールして、ステージを描画原点に合わせます。

```powershell
python -m pip install pyserial
python drawing_automation.py bear --port COM3 --origin-here
```

`--origin-here` は接続時の現在位置を作業座標 XY=0 に設定します。同じ接続を使用中は
各描画前後にGRBLのIdleと原点位置を照合します。
ファイルの最後に作業原点へ戻る指令が入っています。
異常時は停止要求を送り、そのセッションでの描画を中断します。

ラベルの引数を省略すると、標準入力から改行区切りで1件ずつ受け付けます。
無認識時は空行で再受付し、同じラベルが連続して届いた場合は一度だけ描画します。
認識側からは、各フレームの出力を流し込む代わりに、確定した認識イベントを渡してください。

### スイッチを使った起動時の原点復帰

GRBLの `$H` が実機で正常に完了し、XとYのスイッチが対応する軸に作用し、
安全な描画原点の機械座標を確認した後で有効にします。
CoreXYでは、使用しているGRBLの `config.h` でXとYを別々のホーミングサイクルに
設定します。まずUGSで単独確認します。ホーミング実行前にペンを上げてください。

```text
python drawing_automation.py bear --port COM3 --home-origin Xの機械座標 Yの機械座標
```

最後の2項目を、実機で確認した数値（mm）に置き換えます。プログラムは `$H` を実行し、
`G53` でその位置に移動してから `G92 X0 Y0` を送ります。
ホームのスイッチ位置と、紙の描画原点はそれぞれ設定できます。
GRBLの状態応答には MPos が必要です。0.9iで表示されない場合は `$10` を確認してください。
GRBLの位置情報はステップ指令に基づきます。脱調や手で動かした変位を検出するには
再ホーミングまたは位置センサが必要です。
