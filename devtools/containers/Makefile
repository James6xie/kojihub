all:
	podman build -f Dockerfile.f41 -t koji-test-fedora:41
	podman build -f Dockerfile.f42 -t koji-test-fedora:42
	podman build -f Dockerfile.rawhide -t koji-test-fedora:rawhide
	podman build -f Dockerfile.centos7 -t koji-test-centos:7
	podman build -f Dockerfile.centos8 -t koji-test-centos:8
	podman build -f Dockerfile.centos9 -t koji-test-centos:9

