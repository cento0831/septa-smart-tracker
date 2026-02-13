CC = gcc
CFLAGS = -Iinclude -Wall
LDFLAGS = -lm
TARGET = bin/engine.exe

all: $(TARGET)

# Links main.o and kinematics.o together
$(TARGET): src/main.c src/kinematics.c
	@if not exist bin mkdir bin
	$(CC) $(CFLAGS) src/main.c src/kinematics.c -o $(TARGET) $(LDFLAGS)

clean:
	@if exist bin rmdir /s /q bin