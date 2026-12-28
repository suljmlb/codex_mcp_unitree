# G1 Vision Lab

This Ubuntu dashboard is for the lab operator on the wired workstation. It only
binds to loopback. From the repository root, substitute the verified PC2 login
and IPv4 address and run as the normal Ubuntu user.

```sh
/usr/bin/python3 -B camera_lab/server.py --host USER@IPV4 --interface enp6s0 --open
```

Keep the server terminal open. Use the private URL printed there. The URL changes
on restart. Without `--host` the queue, review and practice preview still work.
The lab setup uses Ubuntu Python with OpenCV, NumPy, OpenSSH, GNOME Terminal, the
installed Codex CLI and the private MCP runtime from the kit.

1. Choose **Launch live view**. Practice displays only the bundled images and
   cannot record or score them. For the real view, secure the stationary robot
   with the operator and confirm the lab allows exclusive camera access.
2. **Connect G1 camera** opens a separate terminal for the SSH and sudo prompts.
   Only proceed for the lab's verified host key, camera service and video device.
   Never enter credentials in the page. The connection pauses the existing
   SONIC service, verifies that video4 is a free RealSense YUYV device and
   streams RGB without a motion publisher. Confirm the head view and orientation.
3. For recognition and placement, arrange the scene as shown. **Save frame locally**
   keeps one fresh JPEG. Recognition adds OpenCV's label. Review the image
   before separately authorizing each Codex request. The participant signs in
   to a temporary Codex home and receives no expected labels or previous trials.
   Both an overlapping and an entirely off-sheet base score as OFF.
4. The MCP trial requires synchronized clocks and a fresh stream. It permits
   one new observation, and stores the actual audited JPEG and report. The
   tools are limited to get_task and observe. A successful audit measures
   integration. A single view cannot prove a physical lift or transfer.
5. Press **Disconnect** and check the terminal for restoration before closing
   the dashboard with Ctrl+C. The camera lease ends after about nine minutes
   or after 45 seconds without a dashboard heartbeat. A ten-minute timer on
   PC2 requests restoration independently. If interrupted, have the operator
   verify the camera service. Restoring it does not repair its earlier crash.
   Close the participant's browser login on a shared computer.

The queue counts unique trials with images. Recordings lists every attempt,
including incomplete runs. First-attempt scores retain failed requests as misses.
Records stay under `monday/runs/camera-lab/`, with MCP audits under
`monday/runs/mcp/`. These directories are excluded from Git. Never publish
the local URL, raw frames, account details or audit files.

Run `/usr/bin/python3 -B camera_lab/test_lab.py -v` for disconnected checks.
