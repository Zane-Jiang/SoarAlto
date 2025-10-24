#!/bin/bash
LOGF=log
cd linux
git checkout v5.13-rc6
echo "Checking nomad.patch ..."
[[ -e nomad.patch ]] || exit
git apply nomad.patch
echo "Checking nomad-alto.patch ..."
[[ -e nomad-alto.patch ]] || exit
git apply nomad-alto.patch

echo "make oldconfig ...";
yes "" | make oldconfig  || exit ;
echo "make ...";
make EXTRA_CFLAGS="-Wno-error=use-after-free" -j 21  || exit ;
echo "make INSTALL_MOD_STRIP=1 modules_install ...";
make INSTALL_MOD_STRIP=1 modules_install >> $LOGF 2>&1 || exit ;
echo "make install ...";
make install >> $LOGF 2>&1 || exit;
echo "update-grub ...";
update-grub || exit;

rm $LOGF
cd -;
