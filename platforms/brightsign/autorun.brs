' Signmaster Player for BrightSign (OS 8.5 and later). Copy the contents of
' platforms/brightsign/build/ to the root of an SD card: autorun.brs and the player/ folder.
' Optional provisioning: node platforms/package.mjs brightsign --server URL --key KEY
' Not verified on hardware in this repository; see docs/install/brightsign.md.

Sub Main()
    reg = CreateObject("roRegistrySection", "signmaster")
    msgPort = CreateObject("roMessagePort")

    vm = CreateObject("roVideoMode")
    mode = reg.Read("videomode")
    if mode = "" then mode = "auto"
    vm.SetMode(mode)

    widget = CreatePlayer(msgPort, reg)
    gpio = CreateObject("roControlPort", "BrightSign")
    if gpio <> invalid then gpio.SetPort(msgPort)

    while true
        msg = wait(0, msgPort)
        if type(msg) = "roHtmlWidgetEvent" then
            data = msg.GetData()
            if data.reason = "message" then
                cmd = data.message
                if cmd.action = "audio" then
                    ' Audio routing is fixed when the widget is created, so save and rebuild it.
                    reg.Write("audio", cmd.output)
                    reg.Flush()
                    widget = invalid
                    widget = CreatePlayer(msgPort, reg)
                else if cmd.action = "reboot" then
                    RebootSystem()
                else if cmd.action = "display" then
                    if cmd.on = "1" then vm.SetPowerSaveMode(false) else vm.SetPowerSaveMode(true)
                else if cmd.action = "screenshot" then
                    vm.Screenshot({ filename: "SD:/signmaster-shot.jpg", width: 960, height: 540, filetype: "JPEG", quality: 70, async: 0 })
                    widget.PostJSMessage({ kind: "screenshot", path: "file:///sd:/signmaster-shot.jpg" })
                end if
            else if data.reason = "load-error" then
                sleep(10000)
                widget = invalid
                widget = CreatePlayer(msgPort, reg)
            end if
        end if
    end while
End Sub

Function AudioOutputs(name as String) as Object
    outs = []
    if name = "hdmi" or name = "auto" or name = "" then outs.Push(CreateObject("roAudioOutput", "HDMI"))
    if name = "analog" or name = "auto" or name = "" then outs.Push(CreateObject("roAudioOutput", "Analog:1"))
    if name = "spdif" then outs.Push(CreateObject("roAudioOutput", "SPDIF"))
    if name = "usb" then outs.Push(CreateObject("roAudioOutput", "USB"))
    if name = "none" then outs.Push(CreateObject("roAudioOutput", "none"))
    return outs
End Function

Function CreatePlayer(port as Object, reg as Object) as Object
    vm = CreateObject("roVideoMode")
    rect = CreateObject("roRectangle", 0, 0, vm.GetResX(), vm.GetResY())
    audio = reg.Read("audio")
    config = {
        url: "file:///sd:/player/index.html",
        nodejs_enabled: true,
        brightsign_js_objects_enabled: true,
        javascript_enabled: true,
        mouse_enabled: true,
        storage_path: "SD:/signmaster-storage",
        storage_quota: "10737418240",
        security_params: { websecurity: false },
        hwz_default: "on",
        port: port,
        pcm_audio_outputs: AudioOutputs(audio),
        inspector_server: { port: 0 }
    }
    widget = CreateObject("roHtmlWidget", rect, config)
    widget.Show()
    return widget
End Function
