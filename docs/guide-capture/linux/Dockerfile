# A plain Ubuntu 24.04 desktop-in-a-box for the Linux install pictures: a virtual screen, a window
# manager and GNOME Terminal (the terminal Ubuntu ships), with the libraries Ferry needs so the
# installer finishes without asking for any.
#
#   docker build -t ferry-linux-capture docs/guide-capture/linux
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 TZ=UTC

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl locales xvfb xdotool x11-utils x11-xserver-utils imagemagick ffmpeg openbox dbus-x11 \
        gnome-terminal dconf-cli yaru-theme-gtk yaru-theme-icon fonts-ubuntu fonts-noto-core \
        libgtk-3-0 libepoxy0 libegl1 fuse3 python3 python3-pil \
    && locale-gen en_US.UTF-8 \
    && useradd -m -s /bin/bash alex \
    && rm -rf /var/lib/apt/lists/*

COPY capture.sh inner.sh /usr/local/bin/
COPY curl-stage /usr/local/bin/curl-stage
RUN chmod +x /usr/local/bin/capture.sh /usr/local/bin/inner.sh /usr/local/bin/curl-stage
USER alex
WORKDIR /home/alex
CMD ["/usr/local/bin/capture.sh"]
