Name:           lgtech
Version:        1.0.0
Release:        1%{?dist}
Summary:        Buttons, macros, DPI and lighting for Logitech G mice
License:        MIT
URL:            https://github.com/Fiddywahkan/lgtech
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  desktop-file-utils
BuildRequires:  systemd-rpm-macros
Requires:       python3 >= 3.10
Requires:       python3-gobject
Requires:       python3-cairo
Requires:       python3-evdev
Requires:       gtk4 >= 4.12
Requires:       librsvg2
Requires:       hicolor-icon-theme

%description
Assign any button on a Logitech gaming mouse, including the DPI, sniper and
profile buttons, record macros, set DPI and lighting, and switch profiles with
the active application. Not affiliated with Logitech.

%prep
%autosetup

%build

%install
./install.sh --stage %{buildroot}
rm -rf %{buildroot}%{_licensedir}/%{name}

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/*.desktop

%post
%systemd_user_post lgtech.service
udevadm control --reload || :
udevadm trigger --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc || :

%preun
%systemd_user_preun lgtech.service

%postun
%systemd_user_postun_with_restart lgtech.service

%files
%license LICENSE
%doc README.md CHANGELOG.md docs/*.md
%{_bindir}/lgtech
%{_datadir}/lgtech/
%{_userunitdir}/lgtech.service
%{_udevrulesdir}/70-lgtech.rules
%{_datadir}/applications/io.github.fiddywahkan.lgtech.desktop
%{_metainfodir}/io.github.fiddywahkan.lgtech.metainfo.xml
%{_datadir}/icons/hicolor/scalable/apps/io.github.fiddywahkan.lgtech.svg

%changelog
* Sat Dec 26 2026 LGTECH contributors - 1.0.0-1
- First package
